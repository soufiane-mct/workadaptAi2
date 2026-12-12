import { TestBed } from '@angular/core/testing';
import { ServerApi, ServerLoginResponse, ServerTokenPair, ServerUser } from './server.contract';
import { ServerSessionService } from './server-session.service';
import { ServerTokenStore } from './server-token.store';

/**
 * Session serveur.
 *
 * Le rôle affiché vient toujours de la réponse du serveur : le navigateur
 * n'accorde jamais un rôle par lui-même.
 */
describe('Session serveur', () => {
  let api: {
    login: ReturnType<typeof vi.fn>;
    verifyMfa: ReturnType<typeof vi.fn>;
    register: ReturnType<typeof vi.fn>;
    refresh: ReturnType<typeof vi.fn>;
    logout: ReturnType<typeof vi.fn>;
    me: ReturnType<typeof vi.fn>;
  };

  beforeEach(() => {
    localStorage.clear();
    api = {
      login: vi.fn(),
      verifyMfa: vi.fn(),
      register: vi.fn(),
      refresh: vi.fn(),
      logout: vi.fn().mockResolvedValue(undefined),
      me: vi.fn(),
    };
    TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: ServerTokenStore, useClass: ServerTokenStore },
        { provide: ServerSessionService, useClass: ServerSessionService },
      ],
    });
  });

  afterEach(() => localStorage.clear());

  function session(): ServerSessionService {
    return TestBed.inject(ServerSessionService);
  }

  function jetons(): ServerTokenStore {
    return TestBed.inject(ServerTokenStore);
  }

  it('ouvre une session avec le rôle renvoyé par le serveur', async () => {
    api.login.mockResolvedValue(reponseDeConnexion());
    api.me.mockResolvedValue(compteDeBase());

    const issue = await session().login('nora.martin@exemple.fr', 'motdepasse1');

    expect(issue.kind).toBe('session');
    if (issue.kind !== 'session') {
      return;
    }
    expect(issue.user.role).toBe('MANAGER');
    expect(issue.user.name).toBe('Nora Martin');
    expect(jetons().accessToken()).toBe('access-1');
    expect(session().isAuthenticated()).toBe(true);
  });

  it('n’ouvre aucune session tant que le second facteur n’est pas vérifié', async () => {
    api.login.mockResolvedValue({
      ...reponseDeConnexion(),
      mfa_required: true,
      challenge: 'defi-1',
      access_token: '',
      refresh_token: '',
    });

    const issue = await session().login('nora.martin@exemple.fr', 'motdepasse1');

    expect(issue.kind).toBe('mfa');
    if (issue.kind !== 'mfa') {
      return;
    }
    expect(issue.challenge).toBe('defi-1');
    // Aucun jeton n'est conservé tant que la session n'est pas ouverte.
    expect(jetons().hasSession()).toBe(false);
    expect(session().isAuthenticated()).toBe(false);
    expect(api.me).not.toHaveBeenCalled();
  });

  it('ouvre la session après un code de second facteur accepté', async () => {
    api.verifyMfa.mockResolvedValue(reponseDeConnexion());
    api.me.mockResolvedValue(compteDeBase());

    const user = await session().verifyMfa('defi-1', '123456');

    expect(api.verifyMfa).toHaveBeenCalledWith({ challenge: 'defi-1', code: '123456' });
    expect(user.role).toBe('MANAGER');
    expect(jetons().accessToken()).toBe('access-1');
    expect(session().isAuthenticated()).toBe(true);
  });

  it('n’envoie jamais le mot de passe du serveur dans un registre local', async () => {
    api.login.mockResolvedValue(reponseDeConnexion());
    api.me.mockResolvedValue(compteDeBase());

    await session().login('nora.martin@exemple.fr', 'motdepasse1');

    expect(JSON.stringify(localStorage)).not.toContain('motdepasse1');
  });

  it('crée un compte et ouvre la session', async () => {
    api.register.mockResolvedValue(coupleDeJetons());
    api.me.mockResolvedValue(compteDeBase());

    const user = await session().register({
      firstName: 'Nora',
      lastName: 'Martin',
      email: 'nora.martin@exemple.fr',
      jobTitle: 'Analyste',
      department: 'Opérations',
      role: 'MANAGER',
      password: 'motdepasse1',
    });

    expect(user.role).toBe('MANAGER');
    expect(api.register).toHaveBeenCalledWith(
      expect.objectContaining({
        email: 'nora.martin@exemple.fr',
        first_name: 'Nora',
        last_name: 'Martin',
        role: 'MANAGER',
      }),
    );
  });

  it('restaure la session sans consommer le jeton de rafraîchissement', async () => {
    jetons().save(coupleDeJetons());
    api.me.mockResolvedValue(compteDeBase());

    const user = await session().restore();

    expect(user?.role).toBe('MANAGER');
    // Un simple rechargement ne doit pas faire tourner la rotation : le
    // jeton d'accès, encore valable, suffit.
    expect(api.refresh).not.toHaveBeenCalled();
    expect(api.me).toHaveBeenCalled();
    expect(session().restored()).toBe(true);
  });

  it('renouvelle la session quand le jeton d’accès n’est plus valable', async () => {
    jetons().save(coupleDeJetons());
    api.me.mockRejectedValueOnce(new Error('Jeton expiré.'));
    api.refresh.mockResolvedValue(coupleDeJetons());
    api.me.mockResolvedValue(compteDeBase());

    const user = await session().restore();

    expect(user?.role).toBe('MANAGER');
    expect(api.refresh).toHaveBeenCalledWith('refresh-1');
    expect(session().restored()).toBe(true);
  });

  it('renonce à la session si le jeton n’est plus valable', async () => {
    jetons().save(coupleDeJetons());
    api.me.mockRejectedValue(new Error('Jeton expiré.'));
    api.refresh.mockRejectedValue(new Error('Jeton révoqué.'));

    const user = await session().restore();

    expect(user).toBeNull();
    expect(jetons().hasSession()).toBe(false);
    expect(session().isAuthenticated()).toBe(false);
  });

  it('marque la restauration comme effectuée même sans jeton', async () => {
    const user = await session().restore();

    expect(user).toBeNull();
    expect(session().restored()).toBe(true);
  });

  it('révoque le jeton de rafraîchissement à la déconnexion', async () => {
    api.login.mockResolvedValue(reponseDeConnexion());
    api.me.mockResolvedValue(compteDeBase());
    await session().login('nora.martin@exemple.fr', 'motdepasse1');

    await session().logout();

    expect(api.logout).toHaveBeenCalledWith('refresh-1');
    expect(jetons().hasSession()).toBe(false);
    expect(session().isAuthenticated()).toBe(false);
  });

  it('restaure une session portée par un cookie, sans jeton local', async () => {
    api.me.mockResolvedValue(compteDeBase());

    const user = await session().restore();

    expect(user?.role).toBe('MANAGER');
    expect(api.me).toHaveBeenCalled();
    expect(session().restored()).toBe(true);
  });

  it('ferme une session par cookie sans jeton à transmettre', async () => {
    api.login.mockResolvedValue({ ...reponseDeConnexion(), ...coupleDeJetonCookie() });
    api.me.mockResolvedValue(compteDeBase());
    await session().login('nora.martin@exemple.fr', 'motdepasse1');

    await session().logout();

    expect(api.logout).toHaveBeenCalledWith('');
    expect(jetons().hasSession()).toBe(false);
    expect(session().isAuthenticated()).toBe(false);
  });
});

function coupleDeJetons(): ServerTokenPair {
  return {
    access_token: 'access-1',
    refresh_token: 'refresh-1',
    token_type: 'bearer',
    expires_in: 900,
  };
}

/** Réponse de connexion classique : aucun second facteur demandé. */
function reponseDeConnexion(): ServerLoginResponse {
  return {
    ...coupleDeJetons(),
    mfa_required: false,
    challenge: null,
  };
}

/** Session par cookie httpOnly : le navigateur ne détient aucun jeton. */
function coupleDeJetonCookie(): ServerLoginResponse {
  return {
    access_token: '',
    refresh_token: '',
    token_type: 'bearer',
    expires_in: 900,
    mode: 'cookie',
    mfa_required: false,
    challenge: null,
  };
}

function compteDeBase(): ServerUser {
  return {
    id: 'usr-1',
    email: 'nora.martin@exemple.fr',
    full_name: 'Nora Martin',
    role: 'MANAGER',
    employee_id: 'emp-1',
    department: 'Opérations',
    job_title: 'Responsable de mission',
    role_source: 'SELF_REGISTRATION',
    role_validated: false,
    manager_id: null,
    is_active: true,
    role_rejection_reason: null,
  };
}
