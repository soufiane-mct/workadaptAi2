import { ComponentFixture, TestBed } from '@angular/core/testing';
import { AuthService } from '../../core/auth/auth.service';
import { ServerApi } from '../../core/server/server.contract';
import { SecurityPage } from './security';

/**
 * Sécurité du compte : la double authentification.
 *
 * L'écran ne décide rien : il demande l'état au serveur, et lui renvoie
 * ce que la personne saisit. Le secret affiché ne l'est qu'une fois.
 */
describe('Sécurité du compte', () => {
  let fixture: ComponentFixture<SecurityPage>;
  let component: SecurityPage;
  let api: {
    mfaState: ReturnType<typeof vi.fn>;
    mfaEnroll: ReturnType<typeof vi.fn>;
    mfaActivate: ReturnType<typeof vi.fn>;
    mfaDisable: ReturnType<typeof vi.fn>;
  };

  beforeEach(async () => {
    api = {
      mfaState: vi.fn().mockResolvedValue({ active: false, exigee: true, derniere_verification: null }),
      mfaEnroll: vi.fn().mockResolvedValue({
        secret: 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567',
        uri: 'otpauth://totp/WorkAdapt:nora?secret=ABC',
        active: false,
      }),
      mfaActivate: vi.fn().mockResolvedValue({
        active: true,
        exigee: true,
        derniere_verification: '2026-12-12T10:00:00Z',
      }),
      mfaDisable: vi.fn().mockResolvedValue({
        active: false,
        exigee: true,
        derniere_verification: '2026-12-12T10:00:00Z',
      }),
    };

    await TestBed.configureTestingModule({
      providers: [
        { provide: ServerApi, useValue: api },
        { provide: AuthService, useValue: { serverMode: true } },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(SecurityPage);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('lit l’état du second facteur sur le serveur', async () => {
    await fixture.whenStable();

    expect(api.mfaState).toHaveBeenCalled();
    expect(component.active()).toBe(false);
    expect(component.required()).toBe(true);
  });

  it('demande un enrôlement et affiche le secret une seule fois', async () => {
    await component.startEnrolment();

    expect(api.mfaEnroll).toHaveBeenCalled();
    expect(component.enrolment()?.secret).toBe('ABCDEFGHIJKLMNOPQRSTUVWXYZ234567');
  });

  it('active le second facteur avec un code correct', async () => {
    await component.startEnrolment();
    component.setCode('123456');

    await component.activate();

    expect(api.mfaActivate).toHaveBeenCalledWith({
      secret: 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567',
      code: '123456',
    });
    expect(component.active()).toBe(true);
    // Le secret n'est plus affiché : il ne sera jamais redemandé.
    expect(component.enrolment()).toBeNull();
    expect(component.notice()).toContain('activée');
  });

  it('refuse un code trop court', async () => {
    await component.startEnrolment();
    component.setCode('12');

    await component.activate();

    expect(api.mfaActivate).not.toHaveBeenCalled();
    expect(component.error()).toContain('six chiffres');
  });

  it('exige un code correct pour désactiver', async () => {
    component.setCode('123456');

    await component.disable();

    expect(api.mfaDisable).toHaveBeenCalledWith({ code: '123456' });
    expect(component.active()).toBe(false);
  });

  it('affiche l’erreur du serveur quand le code est refusé', async () => {
    api.mfaActivate.mockRejectedValue(new Error('Code incorrect.'));
    await component.startEnrolment();
    component.setCode('123456');

    await component.activate();

    expect(component.error()).not.toBe('');
    expect(component.active()).toBe(false);
  });
});
