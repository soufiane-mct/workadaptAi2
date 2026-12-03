import process from 'node:process';

/**
 * Pilotage d'une page Chrome par le protocole DevTools.
 *
 * Les recettes navigateur du dépôt partagent le même pilotage : ouvrir une
 * page, évaluer une expression, attendre une condition, observer les
 * exceptions et les appels réseau. Ce module factorise ce socle afin que la
 * recette de démonstration et la recette du mode serveur restent lisibles.
 */

/** Attente simple, en millisecondes. */
export const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * Attend qu'une adresse JSON réponde.
 *
 * Utilisé pour attendre que Chrome expose son port de débogage.
 */
export async function waitForJson(url, timeoutMs = 20000) {
  const started = Date.now();
  let lastError;
  while (Date.now() - started < timeoutMs) {
    try {
      const response = await fetch(url);
      if (response.ok) {
        return await response.json();
      }
    } catch (error) {
      lastError = error;
    }
    await delay(100);
  }
  throw new Error(`Délai dépassé pour ${url}: ${lastError ?? 'réponse indisponible'}`);
}

/**
 * Ouvre une session DevTools sur la première page disponible.
 *
 * La session expose l'évaluation d'expressions, l'attente d'une condition et
 * l'abonnement aux événements du navigateur (exceptions, console, réseau).
 */
export async function connectPage(cdpOrigin) {
  const cibles = await waitForJson(`${cdpOrigin}/json/list`);
  const cible = cibles.find((candidat) => candidat.type === 'page');
  if (!cible?.webSocketDebuggerUrl) {
    throw new Error('Aucune page Chrome disponible pour le test');
  }

  const socket = new WebSocket(cible.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true });
    socket.addEventListener('error', reject, { once: true });
  });

  let nextId = 1;
  const pending = new Map();
  const abonnes = new Map();
  const runtimeExceptions = [];

  socket.addEventListener('message', (event) => {
    const message = JSON.parse(String(event.data));
    if (message.id) {
      const handler = pending.get(message.id);
      if (!handler) {
        return;
      }
      pending.delete(message.id);
      if (message.error) {
        handler.reject(new Error(`${message.error.code}: ${message.error.message}`));
      } else {
        handler.resolve(message.result);
      }
      return;
    }
    if (message.method === 'Runtime.exceptionThrown') {
      runtimeExceptions.push(
        message.params?.exceptionDetails?.text ?? 'Exception JavaScript inconnue',
      );
    }
    for (const handler of abonnes.get(message.method) ?? []) {
      handler(message.params);
    }
  });

  /** Abonne un gestionnaire à un événement du navigateur. */
  function on(method, handler) {
    if (!abonnes.has(method)) {
      abonnes.set(method, []);
    }
    abonnes.get(method).push(handler);
  }

  /** Exécute une commande DevTools et attend sa réponse. */
  function send(method, params = {}) {
    const id = nextId++;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        pending.delete(id);
        reject(new Error(`Délai CDP dépassé pour ${method}`));
      }, 20000);
      pending.set(id, {
        resolve: (value) => {
          clearTimeout(timer);
          resolve(value);
        },
        reject: (error) => {
          clearTimeout(timer);
          reject(error);
        },
      });
      socket.send(JSON.stringify({ id, method, params }));
    });
  }

  /** Évalue une expression dans la page et renvoie sa valeur. */
  async function evaluate(expression) {
    const response = await send('Runtime.evaluate', {
      expression,
      awaitPromise: true,
      returnByValue: true,
    });
    if (response.exceptionDetails) {
      throw new Error(
        `Erreur dans la page: ${response.exceptionDetails.text ?? 'exception inconnue'}\n${expression}`,
      );
    }
    return response.result?.value;
  }

  /** Attend qu'une expression devienne vraie. */
  async function waitFor(expression, label, timeoutMs = 15000) {
    const started = Date.now();
    while (Date.now() - started < timeoutMs) {
      const value = await evaluate(expression);
      if (value) {
        return value;
      }
      await delay(100);
    }
    throw new Error(`Délai dépassé: ${label}`);
  }

  /** Ouvre une route de l'application et attend son chargement. */
  async function navigate(origin, path) {
    await send('Page.navigate', { url: `${origin}${path}` });
    await waitFor("document.readyState === 'complete'", `chargement ${path}`);
  }

  return {
    send,
    evaluate,
    waitFor,
    navigate,
    on,
    runtimeExceptions,
    close: () => socket.close(),
  };
}
