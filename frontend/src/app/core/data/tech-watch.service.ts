import { computed, inject, Injectable, signal } from '@angular/core';
import { EvidenceRef, TechSignal } from '../models';
import { AuditService } from './audit.service';
import { DemoStateStore } from './demo-state.store';
import { GapService } from './gap.service';
import { NotificationService } from './notification.service';
import { ProfileService } from './profile.service';
import { INITIAL_TECH_SIGNALS } from './mock-data';

/**
 * Veille technologique — **mode démonstration uniquement**.
 *
 * Ce service ne fait que tenir la vitrine : les signaux y sont des
 * **fixtures isolées**, stockées dans l'espace local du navigateur. En
 * mode serveur, le service correspondant est
 * `ServerDataService`, et la projection des exigences de marché réelles
 * est faite par le serveur — jamais ici.
 *
 * La veille ne crée pas de formation : elle propose un signal, que le
 * collaborateur peut transformer en écart à traiter ou écarter.
 */
@Injectable({ providedIn: 'root' })
export class TechWatchService {
  private readonly gapService = inject(GapService);
  private readonly notifications = inject(NotificationService);
  private readonly audit = inject(AuditService);
  private readonly profileService = inject(ProfileService);
  private readonly store = inject(DemoStateStore);

  private readonly _signals = signal<TechSignal[]>(
    this.store.read<TechSignal[]>('tech-watch.signals', INITIAL_TECH_SIGNALS),
  );

  readonly signals = computed(() =>
    this._signals().filter((signal) => signal.employeeId === this.profileService.employeeId()),
  );

  readonly highRelevance = computed(() =>
    this.signals().filter((signal) => signal.relevanceLabel === 'HAUTE'),
  );

  /**
   * Répartition des signaux par **nature** de l'exigence de marché.
   *
   * La nature est ce que la veille a établi : une technologie, un outil,
   * une pratique, un cadre. Elle remplace l'ancienne « maturité », qui
   * n'était pas une donnée sourcée.
   */
  readonly byNature = computed(() => ({
    technologie: this.signals().filter((signal) => signal.nature === 'TECHNOLOGIE').length,
    outil: this.signals().filter((signal) => signal.nature === 'OUTIL').length,
    pratique: this.signals().filter((signal) => signal.nature === 'PRATIQUE').length,
    cadre: this.signals().filter((signal) => signal.nature === 'CADRE').length,
  }));

  bySkill(code: string): TechSignal[] {
    return this.signals().filter((signal) => signal.skillCode === code);
  }

  /** Transforme un signal en écart proposé, avec preuve horodatée. */
  promote(signalId: string): { ok: boolean; message: string } {
    const signal = this.signals().find((item) => item.id === signalId);
    if (!signal) {
      return { ok: false, message: 'Signal introuvable dans votre espace.' };
    }

    const existing = this.gapService.bySkill(signal.skillCode, signal.employeeId);
    if (existing) {
      return {
        ok: false,
        message: `Un écart existe déjà sur ${signal.skillLabel} (${existing.currentLevel}/${existing.targetLevel}).`,
      };
    }

    const evidence: EvidenceRef = {
      id: `ev-tw-${signal.id}`,
      at: new Date().toISOString(),
      source: 'TECH_WATCH',
      statement: `${signal.title} — ${signal.nature} : ${signal.summary}`,
      observed: false,
      confidence: signal.relevance,
    };

    const gap = this.gapService.createFromSignal({
      employeeId: signal.employeeId,
      skillCode: signal.skillCode,
      skillLabel: signal.skillLabel,
      currentLevel: 25,
      targetLevel: 60,
      confidence: signal.relevance,
      inference: `Règle serveur : la veille signale « ${signal.title} » comme exigence de marché (pertinence ${signal.relevanceLabel.toLowerCase()}). Aucune pratique observée pour l’instant : le niveau est estimé bas et devra être confirmé par une évaluation.`,
      evidence,
    });

    this._signals.update((signals) =>
      signals.map((item) =>
        item.id === signal.id ? { ...item, status: 'PROMU' as const, hasGap: true } : item,
      ),
    );
    this.persist();

    this.notifications.notify({
      type: 'GAP_DETECTED',
      title: `Écart proposé depuis la veille : ${signal.skillLabel}`,
      message: `${signal.title} a été transformé en écart à traiter. Une évaluation confirmera le niveau réel.`,
      audience: ['EMPLOYEE', 'MANAGER'],
      link: `/app/ecarts/${gap.id}`,
      employeeId: signal.employeeId,
    });

    this.audit.log({
      actor: 'Agent de veille technologique',
      action: 'Signal transformé en écart',
      target: signal.id,
      detail: `${signal.title} → écart ${signal.skillCode}.`,
    });

    return { ok: true, message: `Écart créé sur ${signal.skillLabel}.` };
  }

  dismiss(signalId: string): void {
    const employeeId = this.profileService.employeeId();
    this._signals.update((signals) =>
      signals.filter((signal) => !(signal.id === signalId && signal.employeeId === employeeId)),
    );
    this.persist();
  }

  clearEmployee(employeeId: string): void {
    this._signals.update((signals) => signals.filter((signal) => signal.employeeId !== employeeId));
    this.persist();
  }

  reset(): void {
    this._signals.set(INITIAL_TECH_SIGNALS.map((signal) => ({ ...signal })));
    this.persist();
  }

  private persist(): void {
    this.store.write('tech-watch.signals', this._signals());
  }
}
