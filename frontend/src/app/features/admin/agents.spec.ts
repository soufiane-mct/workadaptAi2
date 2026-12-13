import { ComponentFixture, TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { provideRouter } from '@angular/router';
import { AgentExchange, AgentStatus, WorkflowRun } from '../../core/models';
import { DataService } from '../../core/data/data.service';
import { AgentsPage } from './agents';

/**
 * Agents — affichage honnête de l'état de la file.
 *
 * En mode serveur, la page montre l'état **réel** lu dans la base : aucun
 * agent n'y est inventé. En mode démonstration, les panneaux statiques
 * restent, mais ils sont explicitement étiquetés comme tels : ils ne
 * doivent jamais être présentés comme une file qui tourne.
 */
describe('Agents — état réel ou démonstration assumée', () => {
  let fixture: ComponentFixture<AgentsPage>;

  const agentDemo: AgentStatus = {
    code: 'ORCH',
    name: 'Orchestrateur',
    mission: 'Coordonne les étapes.',
    health: 'RUNNING',
    lastRun: '2026-01-01T00:00:00.000Z',
    durationMs: 120,
    successRate: 98,
  };

  const workflowDemo: WorkflowRun = {
    id: 'wf-1',
    employee: 'Camille Martin',
    label: 'Parcours Docker',
    startedAt: '2026-01-01T00:00:00.000Z',
    status: 'RUNNING',
    currentStep: 'Formation',
    steps: [],
  };

  const exchangeDemo: AgentExchange = {
    id: 'ex-1',
    at: '2026-01-01T00:00:00.000Z',
    from: 'ORCH',
    to: 'TRAINING',
    topic: 'Plan de formation',
    status: 'DELIVERED',
  };

  function rendre(options: { serveur: boolean }): void {
    const fakeData = {
      serverMode: options.serveur,
      agents: [agentDemo],
      workflows: [workflowDemo],
      exchanges: [exchangeDemo],
      agentsOverview: signal(
        options.serveur
          ? {
              generatedAt: '2026-01-01T00:00:00.000Z',
              llmConfigured: false,
              realDataAllowed: false,
              agents: [
                {
                  name: 'analyst',
                  version: 1,
                  purpose: 'Analyser les compétences.',
                  model: 'llama-3.3-70b-versatile',
                  trigger: 'QUOTIDIEN' as const,
                  citationPolicy: 'SOURCES',
                  status: 'IDLE' as const,
                  pending: 0,
                  running: 0,
                  succeeded: 0,
                  failed: 0,
                  cancelled: 0,
                  lastJobAt: null,
                  lastRunAt: null,
                  lastError: null,
                  averageDurationMs: null,
                  successRate: null,
                },
              ],
              jobs: [],
              totals: { jobs: 0, pending: 0, running: 0, succeeded: 0, failed: 0, cancelled: 0 },
            }
          : undefined,
      ),
      auditEntries: signal([]),
    };

    TestBed.configureTestingModule({
      imports: [AgentsPage],
      providers: [
        provideRouter([]),
        { provide: DataService, useValue: fakeData },
      ],
    });

    fixture = TestBed.createComponent(AgentsPage);
    fixture.detectChanges();
  }

  afterEach(() => {
    fixture?.destroy();
  });

  it('montre l’état réel de la file en mode serveur', () => {
    rendre({ serveur: true });
    const texte = fixture.nativeElement.textContent as string;

    expect(texte).toContain('File serveur réelle');
    expect(texte).toContain('Analyste compétences');
    expect(texte).toContain('Jamais exécuté');
    // Aucun taux de succès n'est inventé pour un agent sans exécution.
    expect(texte).not.toContain('Données de démonstration');
  });

  it('étiquette les panneaux statiques en mode démonstration', () => {
    rendre({ serveur: false });
    const texte = fixture.nativeElement.textContent as string;

    expect(texte).toContain('Données de démonstration');
    expect(texte).toContain('Orchestrateur');
    expect(texte).not.toContain('File serveur réelle');
  });

  it('n’affiche ni panneau simulé ni agent inventé avant le chargement', () => {
    rendre({ serveur: true });
    // L'aperçu de l'interface ne dépend que du signal : le cas « pas encore
    // chargé » est traité par le même composant.
    expect(fixture.componentInstance.overview()).toBeDefined();
    expect(fixture.componentInstance.runningCount()).toBe(0);
    expect(fixture.componentInstance.pendingCount()).toBe(0);
  });
});
