import { Routes } from '@angular/router';
import { authGuard } from './core/auth/auth.guard';
import { pendingAccountGuard } from './core/auth/pending-account.guard';
import { publicOnlyGuard } from './core/auth/public-only.guard';
import { roleGuard, roleHomeGuard } from './core/auth/role.guard';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'app' },
  {
    path: 'connexion',
    canActivate: [publicOnlyGuard],
    title: 'Connexion — WorkAdapt AI',
    loadComponent: () => import('./features/auth/login').then((m) => m.Login),
  },
  {
    path: 'inscription',
    canActivate: [publicOnlyGuard],
    title: 'Créer un compte — WorkAdapt AI',
    loadComponent: () => import('./features/auth/register').then((m) => m.Register),
  },
  {
    // Compte inscrit : le rôle demandé attend une validation administrative.
    path: 'compte-en-attente',
    canActivate: [pendingAccountGuard],
    title: 'Compte en attente — WorkAdapt AI',
    loadComponent: () =>
      import('./features/auth/pending-account').then((m) => m.PendingAccount),
  },
  // Anciennes adresses conservées pour les liens déjà partagés.
  { path: 'login', pathMatch: 'full', redirectTo: 'connexion' },
  { path: 'register', pathMatch: 'full', redirectTo: 'inscription' },
  {
    path: 'app',
    canActivate: [authGuard],
    loadComponent: () => import('./shared/layout/shell').then((m) => m.Shell),
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'tableau-de-bord' },
      {
        path: 'acces-refuse',
        title: 'Accès refusé — WorkAdapt AI',
        loadComponent: () =>
          import('./features/auth/access-denied').then((m) => m.AccessDenied),
      },
      {
        // Chaque rôle est conduit vers son propre espace : le tableau de bord
        // est celui du collaborateur et de l'encadrant.
        path: 'tableau-de-bord',
        canActivate: [roleHomeGuard],
        title: 'Tableau de bord — WorkAdapt AI',
        loadComponent: () =>
          import('./features/dashboard/dashboard').then((m) => m.DashboardDispatcher),
      },
      {
        path: 'onboarding',
        canActivate: [roleGuard(['EMPLOYEE', 'MANAGER', 'RH', 'ADMIN'])],
        title: 'Profil professionnel — WorkAdapt AI',
        loadComponent: () =>
          import('./features/employee/onboarding').then((m) => m.Onboarding),
      },
      {
        path: 'collecte',
        canActivate: [roleGuard(['EMPLOYEE'])],
        title: 'Collecte — WorkAdapt AI',
        loadComponent: () =>
          import('./features/employee/collecte').then((m) => m.CollectePage),
      },
      {
        path: 'ecarts',
        canActivate: [roleGuard(['EMPLOYEE'])],
        title: 'Mes écarts — WorkAdapt AI',
        loadComponent: () => import('./features/employee/gaps').then((m) => m.GapsPage),
      },
      {
        path: 'ecarts/:gapId',
        canActivate: [roleGuard(['EMPLOYEE'])],
        title: 'Détail de l’écart — WorkAdapt AI',
        loadComponent: () =>
          import('./features/employee/gap-detail').then((m) => m.GapDetailPage),
      },
      {
        path: 'formations',
        canActivate: [roleGuard(['EMPLOYEE'])],
        title: 'Mes formations — WorkAdapt AI',
        loadComponent: () =>
          import('./features/employee/trainings').then((m) => m.TrainingsPage),
      },
      {
        path: 'formations/:requestId',
        canActivate: [roleGuard(['EMPLOYEE'])],
        title: 'Formation en cours — WorkAdapt AI',
        loadComponent: () =>
          import('./features/training/training-workspace').then((m) => m.TrainingWorkspace),
      },
      {
        path: 'evaluations/:requestId',
        canActivate: [roleGuard(['EMPLOYEE'])],
        title: 'Évaluation — WorkAdapt AI',
        loadComponent: () =>
          import('./features/evaluation/evaluation-workspace').then(
            (m) => m.EvaluationWorkspace,
          ),
      },
      {
        path: 'certificats',
        canActivate: [roleGuard(['EMPLOYEE'])],
        title: 'Mes certificats — WorkAdapt AI',
        loadComponent: () =>
          import('./features/employee/certificates').then((m) => m.CertificatesPage),
      },
      {
        path: 'certificats/:id',
        canActivate: [roleGuard(['EMPLOYEE'])],
        title: 'Certificat — WorkAdapt AI',
        loadComponent: () =>
          import('./features/employee/certificate-detail').then((m) => m.CertificateDetail),
      },
      {
        path: 'veille',
        canActivate: [roleGuard(['EMPLOYEE'])],
        title: 'Veille technologique — WorkAdapt AI',
        loadComponent: () =>
          import('./features/employee/tech-watch').then((m) => m.TechWatchPage),
      },
      {
        path: 'profil',
        canActivate: [roleGuard(['EMPLOYEE'])],
        title: 'Mon profil — WorkAdapt AI',
        loadComponent: () => import('./features/employee/profile').then((m) => m.ProfilePage),
      },
      {
        path: 'entretien',
        canActivate: [roleGuard(['EMPLOYEE'])],
        title: 'Entretien de diagnostic — WorkAdapt AI',
        loadComponent: () => import('./features/employee/interview').then((m) => m.InterviewPage),
      },
      {
        path: 'notifications',
        title: 'Notifications — WorkAdapt AI',
        loadComponent: () =>
          import('./features/notifications/notifications').then((m) => m.NotificationsPage),
      },
      {
        path: 'confidentialite',
        title: 'Confidentialité — WorkAdapt AI',
        loadComponent: () =>
          import('./features/legal/confidentiality').then((m) => m.ConfidentialityPage),
      },
      {
        // Sécurité du compte : double authentification. L'écran est ouvert à
        // tous les rôles : c'est le serveur qui décide si le second facteur
        // est exigé, et qui refuse l'accès aux espaces métier quand il
        // manque.
        path: 'securite',
        title: 'Sécurité du compte — WorkAdapt AI',
        loadComponent: () => import('./features/security/security').then((m) => m.SecurityPage),
      },
      {
        // Provenance des contenus : pour chaque résultat, la règle qui l'a
        // produit. La page est ouverte à tous les rôles : le collaborateur
        // y voit son parcours, l'encadrement voit le sien.
        path: 'origines',
        title: 'Comment sont produits vos résultats — WorkAdapt AI',
        loadComponent: () => import('./features/origines/origins').then((m) => m.OriginsPage),
      },
      {
        // La décision d'approuver un curriculum est réservée au superviseur :
        // aucun rôle technique ne peut le faire.
        path: 'validations',
        canActivate: [roleGuard(['MANAGER'])],
        title: 'Validations — WorkAdapt AI',
        loadComponent: () =>
          import('./features/supervisor/validations').then((m) => m.ValidationsPage),
      },
      {
        path: 'validations/:requestId',
        canActivate: [roleGuard(['MANAGER'])],
        title: 'Revue de parcours — WorkAdapt AI',
        loadComponent: () =>
          import('./features/supervisor/validation-detail').then((m) => m.ValidationDetail),
      },
      {
        path: 'suivi-formations',
        canActivate: [roleGuard(['MANAGER', 'ADMIN'])],
        title: 'Suivi des formations — WorkAdapt AI',
        loadComponent: () =>
          import('./features/supervisor/followup').then((m) => m.FollowupPage),
      },
      {
        path: 'resultats',
        canActivate: [roleGuard(['MANAGER', 'ADMIN'])],
        title: 'Résultats — WorkAdapt AI',
        loadComponent: () =>
          import('./features/supervisor/results').then((m) => m.ResultsPage),
      },
      {
        path: 'equipe',
        canActivate: [roleGuard(['MANAGER', 'ADMIN'])],
        title: 'Mon équipe — WorkAdapt AI',
        loadComponent: () =>
          import('./features/supervisor/team').then((m) => m.TeamPage),
      },
      {
        path: 'agents',
        canActivate: [roleGuard(['ADMIN', 'RH'])],
        title: 'Agents IA — WorkAdapt AI',
        loadComponent: () =>
          import('./features/admin/agents').then((m) => m.AgentsPage),
      },
      {
        path: 'admin',
        canActivate: [roleGuard(['ADMIN'])],
        title: 'Administration — WorkAdapt AI',
        loadComponent: () =>
          import('./features/admin/admin').then((m) => m.AdminPage),
      },
      {
        // Veille technologique : l'agent propose, l'administrateur décide.
        // La publication du catalogue est réservée à l'administrateur.
        path: 'admin/veille',
        canActivate: [roleGuard(['ADMIN'])],
        title: 'Veille technologique — WorkAdapt AI',
        loadComponent: () =>
          import('./features/admin/veille').then((m) => m.VeillePage),
      },
      {
        path: 'rh',
        canActivate: [roleGuard(['RH', 'ADMIN'])],
        title: 'Pilotage RH — WorkAdapt AI',
        loadComponent: () =>
          import('./features/hr/hr-dashboard').then((m) => m.HrDashboard),
      },
      {
        path: 'rh/besoins',
        canActivate: [roleGuard(['RH', 'ADMIN'])],
        title: 'Besoins de formation — WorkAdapt AI',
        loadComponent: () =>
          import('./features/hr/hr-needs').then((m) => m.HrNeedsPage),
      },
      {
        path: 'rh/tendances',
        canActivate: [roleGuard(['RH', 'ADMIN'])],
        title: 'Tendances — WorkAdapt AI',
        loadComponent: () =>
          import('./features/hr/hr-trends').then((m) => m.HrTrendsPage),
      },
      {
        path: 'rh/rapports',
        canActivate: [roleGuard(['RH', 'ADMIN'])],
        title: 'Rapports — WorkAdapt AI',
        loadComponent: () =>
          import('./features/hr/hr-reports').then((m) => m.HrReportsPage),
      },
      {
        path: 'rh/certifications',
        canActivate: [roleGuard(['RH', 'ADMIN'])],
        title: 'Certifications — WorkAdapt AI',
        loadComponent: () =>
          import('./features/hr/hr-certifications').then((m) => m.HrCertificationsPage),
      },
      {
        // Journal nominatif (acteurs humans) : réservé à l'administrateur.
        // Le rôle RH reste sur les vues agrégées, sans identité.
        path: 'rh/audit',
        canActivate: [roleGuard(['ADMIN'])],
        title: 'Journal d’audit — WorkAdapt AI',
        loadComponent: () =>
          import('./features/hr/hr-audit').then((m) => m.HrAuditPage),
      },
      {
        // Annuaire nominatif (nom, e-mail, poste) : réservé à l'administrateur.
        path: 'rh/utilisateurs',
        canActivate: [roleGuard(['ADMIN'])],
        title: 'Utilisateurs — WorkAdapt AI',
        loadComponent: () =>
          import('./features/hr/hr-users').then((m) => m.HrUsersPage),
      },
      { path: '**', redirectTo: 'tableau-de-bord' },
    ],
  },
  { path: '**', redirectTo: 'app' },
];
