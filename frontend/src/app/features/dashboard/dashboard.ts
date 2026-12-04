import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { AuthService } from '../../core/auth/auth.service';
import { EmployeeDashboard } from '../../features/employee/dashboard';
import { ManagerDashboard } from '../../features/supervisor/manager-dashboard';

/**
 * Tableau de bord du collaborateur et de l'encadrant.
 *
 * Les ressources humaines et l'administrateur ont leur propre espace
 * (`/app/rh` et `/app/admin`) : la garde `roleHomeGuard` les y conduit.
 * Aucun écran n'est rendu ici deux fois sous deux adresses.
 */
@Component({
  selector: 'wa-dashboard-dispatcher',
  imports: [EmployeeDashboard, ManagerDashboard],
  template: `
    @switch (role()) {
      @case ('MANAGER') {
        <wa-manager-dashboard />
      }
      @default {
        <wa-employee-dashboard />
      }
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DashboardDispatcher {
  private readonly auth = inject(AuthService);
  readonly role = computed(() => this.auth.role() ?? 'EMPLOYEE');
}
