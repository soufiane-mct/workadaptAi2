import { TestBed } from '@angular/core/testing';
import { AppNotification, Role } from '../models';
import { NotificationService } from './notification.service';

/**
 * Non-régression : une notification adressée à un employé ne doit jamais
 * apparaître chez un autre collaborateur. Les ressources humaines suivent
 * la boucle complète ; un **encadrant** ne suit que la boucle de son équipe.
 */
describe('NotificationService — périmètre employé', () => {
  let service: NotificationService;

  beforeEach(() => {
    TestBed.configureTestingModule({});
    service = TestBed.inject(NotificationService);
  });

  function notify(employeeId: string, audience: Role[] = ['EMPLOYEE', 'MANAGER']): AppNotification {
    return service.notify({
      type: 'TRAINING_COMPLETED',
      title: `Formation terminée ${employeeId}`,
      message: 'Parcours clôturé.',
      audience,
      employeeId,
    });
  }

  it("n'expose à un employé que ses propres notifications", () => {
    notify('emp-0002');

    const forOther = service
      .forRole('EMPLOYEE', 'emp-0001')
      .filter((item) => item.title === 'Formation terminée emp-0002');
    const forOwner = service
      .forRole('EMPLOYEE', 'emp-0002')
      .filter((item) => item.title === 'Formation terminée emp-0002');

    expect(forOther).toHaveLength(0);
    expect(forOwner).toHaveLength(1);
  });

  it("n'expose à l'encadrant que les notifications de son équipe", () => {
    notify('emp-0002');
    notify('emp-0004');

    const equipe = new Set(['emp-0001', 'emp-0002']);
    const pourEncadrant = service.forRole('MANAGER', 'emp-0001', equipe);

    expect(pourEncadrant.filter((item) => item.title === 'Formation terminée emp-0002')).toHaveLength(1);
    expect(pourEncadrant.filter((item) => item.title === 'Formation terminée emp-0004')).toHaveLength(0);
  });

  it("ne montre à l'encadrant aucune notification quand son équipe est inconnue", () => {
    notify('emp-0002');

    expect(service.forRole('MANAGER', 'emp-0001').filter((item) => item.employeeId === 'emp-0002')).toHaveLength(0);
  });

  it('laisse les ressources humaines suivre la boucle complète', () => {
    notify('emp-0002', ['EMPLOYEE', 'MANAGER', 'RH']);

    const pourRh = service
      .forRole('RH', 'emp-0001')
      .filter((item) => item.title === 'Formation terminée emp-0002');

    expect(pourRh).toHaveLength(1);
  });

  it("ne marque comme lu que les notifications visibles par l'employé", () => {
    notify('emp-0002');
    service.markAllRead('EMPLOYEE', 'emp-0001');

    const other = service
      .forRole('EMPLOYEE', 'emp-0002')
      .find((item) => item.title === 'Formation terminée emp-0002');
    const mine = service
      .forRole('EMPLOYEE', 'emp-0001')
      .find((item) => item.employeeId === 'emp-0001');

    expect(other?.read).toBe(false);
    expect(mine?.read).toBe(true);
  });
});
