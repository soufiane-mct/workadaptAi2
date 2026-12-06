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

/** Attend une cible de type page, ou en demande une au navigateur. */
async function attendrePage(cdpOrigin, timeoutMs = 20000) {
  const debut = Date.now();
  let dernieres = [];
  while (Date.now() - debut < timeoutMs) {
    const cibles = await waitForJson(`${cdpOrigin}/json/list`);
    dernieres = cibles;
    const page = cibles.find((candidat) => candidat.type === 'page');
    if (page?.webSocketDebuggerUrl) {
      return page;
    }
    await delay(150);
  }
  // Chrome n'a ouvert aucune page : on lui en demande une explicitement.
  try {
    const reponse = await fetch(`${cdpOrigin}/json/new?url=about:blank`, { method: 'PUT' });
    if (reponse.ok) {
      const page = await reponse.json();
      if (page?.webSocketDebuggerUrl) {
        return page;
      }
    }
  } catch {
    // La création échoue : le message d'erreur ci-dessous l'explique.
  }
  throw new Error(
    'Aucune page Chrome disponible pour le test. Cibles vues : ' +
      (dernieres.map((cible) => cible.type).join(', ') || 'aucune'),
  );
}

/**
 * Ouvre une session DevTools sur la première page disponible.
 *
 * La page peut ne pas exister au premier instant : Chrome vient de démarrer.
 * La session attend donc une cible de type page et, en dernier recours, en
 * demande une au navigateur.
 */
export async function connectPage(cdpOrigin) {
  const cible = await attendrePage(cdpOrigin);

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
      // `text` vaut souvent « Uncaught » : la cause utile est dans la
      // description de l'exception. Sans elle, l'échec est inexploitable.
      const description =
        response.exceptionDetails.exception?.description ??
        response.exceptionDetails.exception?.value ??
        '';
      throw new Error(
        `Erreur dans la page: ${response.exceptionDetails.text ?? 'exception inconnue'}\n${description}\n${expression}`,
      );
    }
    return response.result?.value;
  }

  /**
   * Décrit l'état courant de la page.
   *
   * Ce texte accompagne les messages d'attente expirée : il indique ce que
   * la page montrait réellement au moment de l'échec.
   */
  async function etatDeLaPage() {
    const parties = [];
    try {
      const etat = await evaluate(
        "({ url: location.href, titre: document.title, texte: (document.body?.innerText ?? '').slice(0, 300) })",
      );
      if (etat) {
        parties.push(`URL ${etat.url}`, `titre « ${etat.titre} »`);
        if (etat.texte) {
          parties.push(`texte « ${etat.texte.replace(/\s+/g, ' ').trim()} »`);
        }
      }
    } catch (erreur) {
      parties.push(`état illisible (${erreur.message})`);
    }
    if (runtimeExceptions.length > 0) {
      parties.push(`exceptions : ${runtimeExceptions.slice(0, 3).join(' | ')}`);
    }
    return parties.length > 0 ? ` — ${parties.join(', ')}` : '';
  }

  /**
   * Attend qu'une expression devienne vraie.
   *
   * À l'expiration, le message rappelle ce que la page affichait et les
   * exceptions JavaScript observées : sans cela, un échec dans l'intégration
   * continue n'apprend rien.
   */
  async function waitFor(expression, label, timeoutMs = 30000) {
    const started = Date.now();
    while (Date.now() - started < timeoutMs) {
      const value = await evaluate(expression);
      if (value) {
        return value;
      }
      await delay(100);
    }
    throw new Error(`Délai dépassé: ${label}${await etatDeLaPage()}`);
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
