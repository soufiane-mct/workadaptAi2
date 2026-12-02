import { TestBed } from '@angular/core/testing';
import { GapLifecycle } from '../models';
import { GapService } from './gap.service';
import { TrainingService } from './training.service';

/**
 * Non-régression du cycle de vie d'un écart.
 *
 * Un écart déjà repris ne redescend jamais au statut « pris en compte » :
 * ouvrir une nouvelle demande (remédiation après un échec, approfondissement
 * après une réussite partielle) confirme la reprise, elle ne l'efface pas.
 * La règle est identique à celle du serveur.
 */
describe('Cycle de vie des écarts', () => {
  let gaps: GapService;
  let training: TrainingService;

  beforeEach(() => {
    TestBed.configureTestingModule({});
    gaps = TestBed.inject(GapService);
    training = TestBed.inject(TrainingService);
  });

  function premierEcart() {
    const gap = gaps.gaps()[0];
    expect(gap).toBeDefined();
    return gap!;
  }

  function statut(id: string): GapLifecycle | undefined {
    return gaps.allGaps().find((gap) => gap.id === id)?.status;
  }

  it('promotion en « pris en compte » d’un écart encore nouveau', () => {
    const gap = premierEcart();

    gaps.acknowledge(gap.id);

    expect(statut(gap.id)).toBe('RECONNU');
  });

  it('ne redescend pas un écart partiellement résolu', () => {
    const gap = premierEcart();
    gaps.markPartial(gap.id, gap.currentLevel + 1);

    training.generateForGap({ gap: premierEcart(), format: 'PRACTICAL' });

    expect(statut(gap.id)).toBe('PARTIELLEMENT_RESOLU');
  });

  it('ne redescend pas un écart toujours ouvert', () => {
    const gap = premierEcart();
    gaps.markStillOpen(gap.id, gap.currentLevel, 'Évaluation en attente de reprise.');

    training.generateForGap({ gap: premierEcart(), format: 'PROJECT' });

    expect(statut(gap.id)).toBe('TOUJOURS_OUVERT');
  });

  it('ne redescend pas un écart en formation', () => {
    const gap = premierEcart();
    gaps.markInTraining(gap.id, 'req-en-cours');

    training.generateForGap({ gap: premierEcart(), format: 'SIMULATION' });

    expect(statut(gap.id)).toBe('EN_FORMATION');
  });
});
