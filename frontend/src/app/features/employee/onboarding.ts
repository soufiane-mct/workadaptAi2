import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import {
  CvExtraction,
  DOMAIN_LABELS,
  Domain,
  FORMAT_LABELS,
  OnboardingProfile,
  PastTraining,
  ROLE_DESCRIPTIONS,
  ROLE_LABELS,
  Role,
  SENIORITY_LABELS,
  Seniority,
  TRAINING_FORMATS,
  TrainingFormat,
} from '../../core/models';
import { AuthService } from '../../core/auth/auth.service';
import { WorkAdaptApi, apiErrorMessage } from '../../core/api/api.contract';
import { DataService } from '../../core/data/data.service';
import { DOMAIN_OPTIONS } from '../../core/data/mock-data';

const ROLE_CAPABILITIES: Record<Exclude<Role, 'EMPLOYEE'>, string[]> = {
  MANAGER: [
    'Examiner et approuver les parcours de votre équipe.',
    'Suivre uniquement les collaborateurs qui ont accepté le partage.',
    'Consulter les résultats et les certifications de votre périmètre.',
  ],
  RH: [
    'Piloter les besoins agrégés et les tendances.',
    'Consulter les rapports simulés et les certifications agrégées.',
    'Aucune donnée nominative individuelle n’est exposée.',
  ],
  ADMIN: [
    'Superviser les agents et les flux de travail.',
    'Consulter le journal d’audit et l’annuaire administratif.',
    'Réinitialiser l’état de démonstration sans supprimer les comptes locaux.',
  ],
};

/**
 * Deuxième étape de l'inscription.
 *
 * Un collaborateur complète son profil professionnel, ses préférences et ses
 * consentements. Les autres rôles disposent d'un écran de prise en main :
 * aucun consentement de collecte ne leur est demandé, puisqu'ils ne font pas
 * l'objet d'une collecte de traces professionnelles.
 */
@Component({
  selector: 'wa-onboarding',
  imports: [RouterLink],
  templateUrl: './onboarding.html',
  styleUrl: './onboarding.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Onboarding {
  private readonly auth = inject(AuthService);
  private readonly data = inject(DataService);
  private readonly api = inject(WorkAdaptApi);

  readonly isEmployee = computed(() => this.auth.role() === 'EMPLOYEE');
  /** Vrai quand le serveur est l'autorité des données du collaborateur. */
  readonly serverMode = this.data.serverMode;
  /** Où sont réellement enregistrées les informations du profil. */
  readonly destinationProfil = computed(() =>
    this.serverMode
      ? 'enregistrées et transmises au serveur'
      : 'enregistrées dans ce navigateur (mode démonstration)',
  );
  /** Libellé du bouton d'enregistrement, selon le mode réel. */
  readonly libelleEnregistrement = computed(() =>
    this.serverMode
      ? 'Enregistrer et transmettre au serveur'
      : 'Enregistrer (mode démonstration)',
  );
  readonly role = computed<Role>(() => this.auth.role() ?? 'EMPLOYEE');
  readonly roleLabel = computed(() => ROLE_LABELS[this.role()]);
  readonly roleDescription = computed(() => ROLE_DESCRIPTIONS[this.role()]);
  readonly capabilities = computed<string[]>(() => {
    const role = this.role();
    return role === 'EMPLOYEE' ? [] : ROLE_CAPABILITIES[role];
  });

  readonly domainOptions = DOMAIN_OPTIONS;
  readonly domainLabels = DOMAIN_LABELS;
  readonly seniorityLabels = SENIORITY_LABELS;
  readonly formats = TRAINING_FORMATS;
  readonly formatLabels = FORMAT_LABELS;
  readonly domains = Object.keys(DOMAIN_LABELS) as Domain[];
  readonly seniorities = Object.keys(SENIORITY_LABELS) as Seniority[];

  readonly firstName = signal('');
  readonly lastName = signal('');
  readonly email = signal('');
  readonly department = signal('');
  readonly jobTitle = signal('');
  readonly domain = signal<Domain>('DEV');
  readonly seniority = signal<Seniority>('CONFIRMED');
  readonly tools = signal('');
  readonly projects = signal('');
  readonly objectives = signal('');
  readonly weeklyHours = signal(6);
  readonly preferences = signal<TrainingFormat[]>(['PRACTICAL', 'MULTIMEDIA']);
  readonly consentCollect = signal(false);
  readonly consentShare = signal(false);
  readonly pastTrainings = signal<PastTraining[]>([]);
  readonly cv = signal<CvExtraction | undefined>(undefined);
  /** Fichier réel choisi par le collaborateur, en attente d'envoi au serveur. */
  readonly cvFile = signal<File | undefined>(undefined);
  readonly message = signal('');
  readonly error = signal('');
  readonly busy = signal(false);

  constructor() {
    const account = this.auth.user();
    if (account) {
      const parts = account.name.split(' ').filter((part) => part.length > 0);
      this.firstName.set(parts[0] ?? '');
      this.lastName.set(parts.slice(1).join(' '));
      this.email.set(account.email);
      this.department.set(account.department);
      this.jobTitle.set(account.jobTitle);
    }

    if (!this.isEmployee()) {
      return;
    }

    const profile = this.data.profile();
    if (profile.firstName) {
      this.firstName.set(profile.firstName);
      this.lastName.set(profile.lastName);
      this.email.set(profile.email);
      this.department.set(profile.department);
      this.jobTitle.set(profile.jobTitle);
      this.domain.set(profile.domain);
      this.seniority.set(profile.seniority);
      this.tools.set(profile.tools.join(', '));
      this.projects.set(profile.projects.join(', '));
      this.objectives.set(profile.objectives.join('\n'));
      this.weeklyHours.set(profile.weeklyHours);
      this.preferences.set([...profile.preferences]);
      this.consentCollect.set(profile.consent.collect);
      this.consentShare.set(profile.consent.shareWithSupervisor);
      this.pastTrainings.set([...profile.pastTrainings]);
      this.cv.set(profile.cv);
    }
  }

  toggleFormat(format: TrainingFormat): void {
    this.preferences.update((current) =>
      current.includes(format) ? current.filter((item) => item !== format) : [...current, format],
    );
  }

  isPreferred(format: TrainingFormat): boolean {
    return this.preferences().includes(format);
  }

  /**
   * Choix du CV par le collaborateur.
   *
   * Le fichier est **retenu tel quel** : aucune analyse n'est inventée à
   * partir de son nom. Le document part au serveur, qui en extrait le texte
   * et relève les termes qu'il contient réellement.
   */
  onFile(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) {
      return;
    }
    this.cvFile.set(file);
    this.cv.set(undefined);
    this.error.set('');
    this.message.set(
      `CV « ${file.name} » prêt (${Math.round(file.size / 1024)} Ko). ` +
        'Il sera transmis au serveur lors de l’enregistrement du profil.',
    );
  }

  addPastTraining(): void {
    this.pastTrainings.update((items) => [
      ...items,
      {
        id: `pt-${Date.now()}`,
        title: '',
        provider: '',
        year: new Date().getFullYear() - 1,
        completed: true,
      },
    ]);
  }

  updatePastTraining(id: string, patch: Partial<PastTraining>): void {
    this.pastTrainings.update((items) =>
      items.map((item) => (item.id === id ? { ...item, ...patch } : item)),
    );
  }

  removePastTraining(id: string): void {
    this.pastTrainings.update((items) => items.filter((item) => item.id !== id));
  }

  async submit(event: Event): Promise<void> {
    event.preventDefault();
    this.error.set('');
    if (!this.isEmployee() || this.busy()) {
      return;
    }
    if (!this.firstName().trim() || !this.lastName().trim() || !this.email().trim()) {
      this.error.set('Nom, prénom et adresse professionnelle sont obligatoires.');
      return;
    }
    if (!this.jobTitle().trim()) {
      this.error.set('Le poste occupé est obligatoire pour estimer les compétences attendues.');
      return;
    }
    if (!this.consentCollect()) {
      this.error.set(
        'Le consentement de collecte est requis : sans lui, aucun diagnostic ne peut être produit.',
      );
      return;
    }

    const account = this.auth.user();
    const current = this.data.profile();
    const profile: OnboardingProfile = {
      ...current,
      userId: account?.id ?? current.userId,
      employeeId: account?.employeeId ?? current.employeeId,
      firstName: this.firstName().trim(),
      lastName: this.lastName().trim(),
      email: this.email().trim(),
      department: this.department().trim() || 'Non renseigné',
      jobTitle: this.jobTitle().trim(),
      domain: this.domain(),
      seniority: this.seniority(),
      tools: this.splitList(this.tools()),
      projects: this.splitList(this.projects()),
      objectives: this.objectives()
        .split('\n')
        .map((line) => line.trim())
        .filter((line) => line.length > 0),
      weeklyHours: this.weeklyHours(),
      preferences: this.preferences().length > 0 ? this.preferences() : ['PRACTICAL'],
      consent: {
        collect: this.consentCollect(),
        shareWithSupervisor: this.consentShare(),
        // Le transfert vers le fournisseur IA (Groq, hors UE) reste
        // **distinct** : l'assistant d'accueil ne l'accorde pas à la
        // place de la personne.
        aiTransfer: false,
        at: new Date().toISOString(),
      },
      cv: this.cv(),
      pastTrainings: this.pastTrainings().filter((training) => training.title.trim().length > 0),
      updatedAt: new Date().toISOString(),
    };

    this.busy.set(true);
    try {
      if (this.data.serverMode) {
        // Le CV part avant le profil : son analyse peut alimenter la boucle
        // d'analyse des compétences.
        const fichier = this.cvFile();
        if (fichier) {
          const analyse = await this.data.uploadCv(fichier);
          this.cv.set(analyse);
          this.cvFile.set(undefined);
        }
        await this.data.saveProfile(profile);
        await this.data.setConsent({
          collect: this.consentCollect(),
          shareWithSupervisor: this.consentShare(),
        });
        // Le serveur applique le profil et les consentements : le fil de
        // collecte réel alimente ensuite le diagnostic.
        const competencies = this.cv()?.skills.length ?? 0;
        this.message.set(
          competencies > 0
            ? `Profil enregistré. CV analysé par le serveur : ${competencies} compétence(s) ` +
                'citée(s) dans le document. La collecte continue et vos écarts se précisent ' +
                'au fil des observations.'
            : 'Profil enregistré. Le serveur applique vos consentements et continue la ' +
                'collecte : vos écarts se précisent au fil des observations.',
        );
        return;
      }
      const send = await this.api.submitProfile(profile);
      if (!send.accepted) {
        this.error.set(send.summary);
        return;
      }
      await this.api.runInitialCollection(profile);
      this.message.set(
        `Profil enregistré et transmis. ${send.summary} La collecte continue et recalculera vos écarts.`,
      );
    } catch (error) {
      this.error.set(apiErrorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }

  private splitList(value: string): string[] {
    return value
      .split(',')
      .map((item) => item.trim())
      .filter((item) => item.length > 0);
  }
}
