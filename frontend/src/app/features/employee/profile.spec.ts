import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { AuthService } from '../../core/auth/auth.service';
import { ProfileService } from '../../core/data/profile.service';
import { provideWorkAdaptApi } from '../../core/api/api.provider';
import { ProfilePage } from './profile';

/**
 * Non-régression du formulaire « Mon profil professionnel ».
 *
 * En mode serveur, le profil arrive **après** le premier rendu. Le formulaire
 * doit alors refléter les données du serveur : sinon la page affiche un
 * formulaire vide et l'enregistrement est refusé, alors que le compte porte
 * déjà ces informations. Une saisie de la personne reste prioritaire.
 */
describe('Profil professionnel', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('remplit le formulaire quand le profil arrive après le rendu', () => {
    TestBed.configureTestingModule({
      imports: [ProfilePage],
      providers: [provideRouter([]), provideWorkAdaptApi()],
    });
    const auth = TestBed.inject(AuthService);
    const profiles = TestBed.inject(ProfileService);
    auth.login('EMPLOYEE');

    const fixture = TestBed.createComponent(ProfilePage);
    const component = fixture.componentInstance;
    fixture.detectChanges();

    profiles.updateProfile({
      firstName: 'Camille',
      lastName: 'Durand',
      email: 'camille.durand@exemple.test',
      jobTitle: 'Développeuse serveur',
    });
    fixture.detectChanges();

    expect(component.firstName()).toBe('Camille');
    expect(component.lastName()).toBe('Durand');
    expect(component.email()).toBe('camille.durand@exemple.test');
    expect(component.jobTitle()).toBe('Développeuse serveur');
  });

  it('ne réécrit pas une saisie de la personne', () => {
    TestBed.configureTestingModule({
      imports: [ProfilePage],
      providers: [provideRouter([]), provideWorkAdaptApi()],
    });
    const auth = TestBed.inject(AuthService);
    const profiles = TestBed.inject(ProfileService);
    auth.login('EMPLOYEE');

    const fixture = TestBed.createComponent(ProfilePage);
    const component = fixture.componentInstance;
    fixture.detectChanges();

    // La personne corrige le prénom : le formulaire ne doit plus être
    // réécrit quand le profil change ensuite.
    const champ = fixture.nativeElement.querySelector('input.wa-input') as HTMLInputElement;
    champ.value = 'Saisie manuelle';
    champ.dispatchEvent(new Event('input', { bubbles: true }));
    fixture.detectChanges();
    expect(component.firstName()).toBe('Saisie manuelle');

    profiles.updateProfile({ firstName: 'Camille' });
    fixture.detectChanges();

    expect(component.firstName()).toBe('Saisie manuelle');
  });
});
