import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Type } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import {
  MultimediaProgram,
  TrainingFormat,
  TrainingProgram,
} from '../../core/models';
import { DataService } from '../../core/data/data.service';
import { GapService } from '../../core/data/gap.service';
import { TrainingService } from '../../core/data/training.service';
import { HttpServerApi } from '../../core/server/http-server.api';
import { ServerTokenStore } from '../../core/server/server-token.store';
import { AiTutoredWorkspace } from './ai-tutored-workspace';
import { CollaborativeWorkspace } from './collaborative-workspace';
import { InteractiveWorkspace } from './interactive-workspace';
import { MultimediaWorkspace } from './multimedia-workspace';
import { PracticalWorkspace } from './practical-workspace';
import { ProjectWorkspace } from './project-workspace';
import { SimulationWorkspace } from './simulation-workspace';
import { TrainingWorkspace } from './training-workspace';

type WorkspaceComponent =
  | MultimediaWorkspace
  | InteractiveWorkspace
  | PracticalWorkspace
  | ProjectWorkspace
  | SimulationWorkspace
  | AiTutoredWorkspace
  | CollaborativeWorkspace;

/** Les sept formats, et l'espace qui les rend. */
const FORMATS: { format: TrainingFormat; component: Type<WorkspaceComponent> }[] = [
  { format: 'MULTIMEDIA', component: MultimediaWorkspace },
  { format: 'INTERACTIVE', component: InteractiveWorkspace },
  { format: 'PRACTICAL', component: PracticalWorkspace },
  { format: 'PROJECT', component: ProjectWorkspace },
  { format: 'SIMULATION', component: SimulationWorkspace },
  { format: 'AI_TUTORED', component: AiTutoredWorkspace },
  { format: 'COLLABORATIVE', component: CollaborativeWorkspace },
];

/**
 * Pose une raison sur la première unité d'un parcours.
 *
 * La raison est une donnée du parcours : elle est posée **par le
 * serveur**, jamais par l'interface. Le test la pose donc comme le
 * serveur le ferait, puis vérifie qu'elle est rendue.
 */
function poserRaison(program: TrainingProgram, raison: string): void {
  switch (program.format) {
    case 'MULTIMEDIA':
      program.episodes[0].reason = raison;
      break;
    case 'INTERACTIVE':
      program.drillSets[0].reason = raison;
      break;
    case 'PRACTICAL':
      program.labs[0].reason = raison;
      break;
    case 'PROJECT':
      program.milestones[0].reason = raison;
      break;
    case 'SIMULATION':
      program.scenarios[0].reason = raison;
      break;
    case 'AI_TUTORED':
      program.tutorSessions[0].reason = raison;
      break;
    case 'COLLABORATIVE':
      program.sprints[0].reason = raison;
      break;
    default:
      break;
  }
}

describe('Curriculum composé par un agent — origine et justification', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [TrainingWorkspace],
      providers: [provideRouter([])],
    });
  });

  /** Demande de formation et parcours déterministe du collaborateur de test. */
  function demande(format: TrainingFormat = 'MULTIMEDIA') {
    const training = TestBed.inject(TrainingService);
    const gap = TestBed.inject(GapService).gaps()[0]!;
    const request = training.generateForGap({ gap, format });
    const program = training.programFor(request.id)!;
    return { training, request, program };
  }

  /** Rend l'espace de formation et renvoie son élément racine. */
  function rendre(requestId: string): HTMLElement {
    const fixture = TestBed.createComponent(TrainingWorkspace);
    fixture.componentRef.setInput('requestId', requestId);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('affiche le modèle qui a composé le parcours, quand un agent l’a produit', () => {
    const { request, program } = demande();
    (program as MultimediaProgram).origin = 'AGENT';
    (program as MultimediaProgram).generatorModel = 'openai/gpt-oss-120b';

    const racine = rendre(request.id);

    const badge = racine.querySelector('.ws-badge--agent');
    expect(badge).not.toBeNull();
    expect(badge?.textContent).toContain('openai/gpt-oss-120b');
    expect(badge?.textContent).toContain('validé par le serveur');
  });

  it('n’affiche aucun badge sur un parcours écrit par les règles du serveur', () => {
    const { request, program } = demande();
    (program as MultimediaProgram).origin = 'DETERMINISTE';
    (program as MultimediaProgram).generatorModel = undefined;

    const racine = rendre(request.id);

    expect(racine.querySelector('.ws-badge--agent')).toBeNull();
    // Le parcours déterministe ne porte pas non plus de raison d'unité.
    expect(racine.querySelector('.ws-unit__reason')).toBeNull();
  });

  it('demande la recomposition par le serveur, sans appeler de fournisseur', async () => {
    const { request } = demande();
    const data = TestBed.inject(DataService);
    const demande_ = vi
      .spyOn(data, 'regenerateTrainingProgram')
      .mockResolvedValue({
        ok: true,
        message: 'Recomposition demandée : le travail est en attente du formateur.',
      });

    const fixture = TestBed.createComponent(TrainingWorkspace);
    fixture.componentRef.setInput('requestId', request.id);
    fixture.detectChanges();

    const bouton = Array.from(
      (fixture.nativeElement as HTMLElement).querySelectorAll('button'),
    ).find((element) => element.textContent?.includes('recomposition'));
    expect(bouton).toBeDefined();
    bouton!.click();
    await fixture.whenStable();
    fixture.detectChanges();

    // La seule interaction est l'appel au service de données : le navigateur
    // ne joint aucun modèle et n'appelle aucun fournisseur.
    expect(demande_).toHaveBeenCalledTimes(1);
    expect(demande_).toHaveBeenCalledWith(request.id);
    expect((fixture.nativeElement as HTMLElement).textContent).toContain(
      'le travail est en attente du formateur',
    );
  });

  it('ne propose pas de recomposition quand le parcours est commencé', () => {
    const { request, training } = demande();
    training.approve(request.id, 'Parcours approuvé pour le test.');
    training.start(request.id);

    const racine = rendre(request.id);

    expect(racine.textContent).not.toContain('Demander une recomposition');
  });

  for (const { format, component } of FORMATS) {
    it(`affiche la raison de l’unité dans le format ${format}`, () => {
      const training = TestBed.inject(TrainingService);
      const gap = TestBed.inject(GapService).gaps()[0]!;
      const request = training.generateForGap({ gap, format });
      const program = training.programFor(request.id)!;
      const raison = `Cette unité répond directement à l’écart de niveau observé — ${format}.`;
      poserRaison(program, raison);
      const progress = training.progressFor(request.id)!;

      const fixture = TestBed.createComponent(component);
      fixture.componentRef.setInput('request', request);
      fixture.componentRef.setInput('program', program);
      fixture.componentRef.setInput('progress', progress);
      fixture.componentRef.setInput('editable', true);
      fixture.detectChanges();

      const bloc = (fixture.nativeElement as HTMLElement).querySelector('.ws-unit__reason');
      expect(bloc).not.toBeNull();
      expect(bloc?.textContent).toContain(raison);
      fixture.destroy();
    });
  }
});

describe('Adaptateur HTTP — recomposition du curriculum', () => {
  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ServerTokenStore, useClass: ServerTokenStore },
      ],
    });
  });

  afterEach(() => localStorage.clear());

  function api(): HttpServerApi {
    return TestBed.runInInjectionContext(() => new HttpServerApi());
  }

  function controller(): HttpTestingController {
    return TestBed.inject(HttpTestingController);
  }

  /** Session authentifiée : les routes de formation exigent un jeton. */
  function ouvrirSession(): void {
    TestBed.inject(ServerTokenStore).save({
      access_token: 'access-1',
      refresh_token: 'refresh-1',
      token_type: 'bearer',
      expires_in: 900,
    });
  }

  it('passe par la route serveur, sans joindre de modèle ni de fournisseur', async () => {
    ouvrirSession();
    const promesse = api().regenerateTrainingProgram('req-1');

    const requete = controller().expectOne(
      (candidat) =>
        candidat.url.split('?')[0] === '/formations/demandes/req-1/programme/regenerer',
    );
    expect(requete.request.method).toBe('POST');
    expect(requete.request.body).toEqual({});

    requete.flush({
      statut: 'EN_ATTENTE',
      message: 'Recomposition demandée : le travail est en attente du formateur.',
      code_erreur: null,
      job_id: 'job-1',
      termine_le: null,
      plan: null,
    });

    const etat = await promesse;
    expect(etat.statut).toBe('EN_ATTENTE');
    expect(etat.job_id).toBe('job-1');
  });

  it('lit l’origine du parcours depuis le serveur', async () => {
    ouvrirSession();
    const promesse = api().trainingProgramOrigin('req-2');

    const requete = controller().expectOne(
      (candidat) =>
        candidat.url.split('?')[0] === '/formations/demandes/req-2/programme/origine',
    );
    requete.flush({
      origin: 'AGENT',
      version: 2,
      generator_run_id: 'run-1',
      model: 'openai/gpt-oss-120b',
      libelle: 'Curriculum composé par le modèle openai/gpt-oss-120b',
    });

    const origine = await promesse;
    expect(origine.origin).toBe('AGENT');
    expect(origine.model).toBe('openai/gpt-oss-120b');
  });
});
