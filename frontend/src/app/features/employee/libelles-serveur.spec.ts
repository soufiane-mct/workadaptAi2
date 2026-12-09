import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { provideWorkAdaptApi } from '../../core/api/api.provider';
import { AuthService } from '../../core/auth/auth.service';
import { DataService } from '../../core/data/data.service';
import { Onboarding } from './onboarding';
import { ProfilePage } from './profile';

/**
 * Non-régression des libellés d'action.
 *
 * L'interface doit dire **où les données sont réellement conservées** :
 *
 * - en mode serveur, le profil part au serveur ;
 * - en mode démonstration, rien n'est envoyé : ni serveur, ni modèle.
 *
 * Un libellé qui promet une transmission à une « IA » inexistante, ou à un
 * serveur absent du mode démonstration, est une faute : la recette l'a
 * constaté dans l'interface réelle.
 */
describe('Libellés — où les données sont réellement conservées', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  /** Monte un composant collaborateur, en mode serveur ou en mode démonstration. */
  function monterCollaborateur<T>(
    type: new (...args: never[]) => T,
    modeServeur: boolean,
  ): { instance: T; html: string } {
    TestBed.configureTestingModule({
      imports: [type as never],
      providers: [provideRouter([]), provideWorkAdaptApi()],
    });
    if (modeServeur) {
      // Le mode serveur est une propriété de l'instance de données partagée.
      const data = TestBed.inject(DataService);
      Object.defineProperty(data, 'serverMode', { value: true, configurable: true });
    }
    const auth = TestBed.inject(AuthService);
    auth.login('EMPLOYEE');

    const fixture = TestBed.createComponent(type as never);
    fixture.detectChanges();
    return {
      instance: fixture.componentInstance as T,
      html: (fixture.nativeElement.textContent as string) ?? '',
    };
  }

  it('l’onboarding annonce le serveur quand le serveur est l’autorité', () => {
    const { instance } = monterCollaborateur(Onboarding, true);

    expect(instance.libelleEnregistrement()).toBe('Enregistrer et transmettre au serveur');
    expect(instance.destinationProfil()).toContain('transmises au serveur');
  });

  it('l’onboarding ne promet pas de serveur en mode démonstration', () => {
    const { instance } = monterCollaborateur(Onboarding, false);

    expect(instance.libelleEnregistrement()).toBe('Enregistrer (mode démonstration)');
    expect(instance.destinationProfil()).toContain('ce navigateur');
  });

  it('la page profil annonce une transmission simulée en mode démonstration', () => {
    const { html } = monterCollaborateur(ProfilePage, false);

    expect(html).toContain('Transmission du profil (démonstration)');
    expect(html).toContain('Simuler la transmission du profil');
    // Aucune promesse d'envoi à une « IA » ni à un serveur en démonstration.
    expect(html).not.toContain('à l’IA');
    expect(html).not.toContain('Envoyer le profil au serveur');
  });

  it('la page profil ne propose le panneau de démonstration qu’en mode démonstration', () => {
    const { html } = monterCollaborateur(ProfilePage, true);

    expect(html).toContain('Vos données sont hébergées par le serveur');
    expect(html).not.toContain('Transmission du profil (démonstration)');
  });
});
