import { TestBed } from '@angular/core/testing';
import { AuthService } from '../auth/auth.service';
import { DataService } from './data.service';

/**
 * Périmètre d'équipe de l'encadrant (démonstration hors ligne).
 *
 * Le cloisonnement est une règle du **serveur** : en mode serveur, l'API
 * filtre déjà. La démonstration le reflète pour que l'écran d'encadrement
 * montre la même réalité : un encadrant ne voit que ses collaborateurs
 * directs, jamais ceux d'un autre encadrant.
 */
describe('Périmètre d’équipe de l’encadrant', () => {
  let auth: AuthService;
  let data: DataService;

  beforeEach(() => {
    TestBed.configureTestingModule({});
    auth = TestBed.inject(AuthService);
    data = TestBed.inject(DataService);
  });

  it('n’affiche que les collaborateurs directs de l’encadrant connecté', () => {
    auth.loginById('usr-0002'); // Ahmed, encadrant de l’équipe ingénierie

    const equipe = data.supervisorTeam();

    expect(equipe.map((membre) => membre.id)).toEqual(['emp-0001']);
  });

  it('ne montre à un autre encadrant aucun collaborateur de l’équipe voisine', () => {
    auth.loginById('usr-0005'); // Bruno, encadrant de l’équipe data

    expect(data.supervisorTeam()).toHaveLength(0);
    expect(data.followUps()).toHaveLength(0);
    expect(data.supervisorCertificates()).toHaveLength(0);
  });

  it('laisse les ressources humaines voir l’organisation entière', () => {
    auth.login('RH');

    expect(data.followUps().length).toBeGreaterThan(0);
  });
});
