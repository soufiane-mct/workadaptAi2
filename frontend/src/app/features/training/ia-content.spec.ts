import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { UnitIaContent } from '../../core/models';
import { IaContent } from './ia-content';

/**
 * Contenu rédigé par un agent — rendu.
 *
 * Le contenu rédigé par l'agent **complète** le parcours déterministe : il
 * ne le remplace pas. Ce composant montre le texte écrit pour le
 * collaborateur, et **rien d'autre** : ni durée, ni seuil, ni critère de
 * validation — ces éléments-là restent ceux du serveur, et l'interface ne
 * les affiche pas à côté du texte de l'agent.
 *
 * Une section vide n'existe pas : l'interface ne montre jamais un titre
 * suivi de rien.
 */
@Component({
  selector: 'wa-test-ia-content',
  imports: [IaContent],
  template: '<wa-ia-content [content]="content" />',
})
class TestIaContent {
  content: UnitIaContent = {};
}

describe('Contenu rédigé par un agent — rendu', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ imports: [TestIaContent] });
  });

  function rendre(contenu: UnitIaContent): HTMLElement {
    const fixture = TestBed.createComponent(TestIaContent);
    fixture.componentInstance.content = contenu;
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('montre les sections qui portent du contenu', () => {
    const element = rendre({
      resume: 'Vous allez lancer un conteneur et lire ses journaux.',
      consignes: ['Lancez le conteneur.', 'Lisez les journaux.'],
      exemples: ['Le tableau de bord de suivi de production.'],
    });

    expect(element.textContent).toContain('Contenu personnalisé pour vous');
    expect(element.textContent).toContain('Ce que vous allez faire');
    expect(element.textContent).toContain('Vous allez lancer un conteneur');
    expect(element.textContent).toContain('Consignes');
    expect(element.textContent).toContain('Lancez le conteneur.');
    expect(element.textContent).toContain('Exemples');
    expect(element.textContent).toContain('Le tableau de bord de suivi de production.');
  });

  it('ne montre aucune section vide', () => {
    const element = rendre({
      resume: 'Vous allez lancer un conteneur et lire ses journaux.',
      questions: [],
      indices: ['   '],
      signaux: undefined,
    });

    expect(element.textContent).toContain('Ce que vous allez faire');
    expect(element.textContent).not.toContain('Questions');
    expect(element.textContent).not.toContain('Indices');
    expect(element.textContent).not.toContain('Signaux');
  });

  it('ne montre rien quand le contenu est vide', () => {
    const element = rendre({});

    expect(element.querySelector('.ia-content')).toBeNull();
    expect(element.textContent?.trim()).toBe('');
  });

  it('montre une liste d’un seul élément comme un paragraphe', () => {
    const element = rendre({ exemples: ['Un exemple unique.'] });

    expect(element.querySelector('.ia-content__section p')?.textContent).toContain(
      'Un exemple unique.',
    );
    expect(element.querySelector('.ia-content__section ul')).toBeNull();
  });

  it('montre plusieurs éléments comme une liste', () => {
    const element = rendre({ exemples: ['Premier exemple.', 'Second exemple.'] });

    const items = element.querySelectorAll('.ia-content__section li');
    expect(items.length).toBe(2);
    expect(items[0].textContent).toContain('Premier exemple.');
    expect(items[1].textContent).toContain('Second exemple.');
  });

  it('rappelle que le serveur garde la main sur les décisions', () => {
    const element = rendre({ resume: 'Vous allez lancer un conteneur.' });

    expect(element.textContent).toContain('Les durées, les seuils et');
    expect(element.textContent).toContain('critères de validation restent ceux du serveur');
  });
});
