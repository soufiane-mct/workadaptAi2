import { ComponentFixture, TestBed } from '@angular/core/testing';
import { SkillBar } from './skill-bar';

/**
 * Barre de niveau : un niveau absent n'est jamais présenté comme un 0.
 *
 * L'interface affiche « Niveau non évalué » quand la compétence n'a pas de
 * niveau évalué : c'est la seule formulation acceptable pour une exposition
 * observée.
 */
describe('Barre de niveau', () => {
  let fixture: ComponentFixture<SkillBar>;

  beforeEach(() => {
    TestBed.configureTestingModule({ imports: [SkillBar] });
    fixture = TestBed.createComponent(SkillBar);
  });

  function rendre(level: number | null, target: number): string {
    fixture.componentRef.setInput('level', level);
    fixture.componentRef.setInput('target', target);
    fixture.detectChanges();
    return fixture.nativeElement.textContent as string;
  }

  it('affiche « Niveau non évalué » quand le niveau est absent', () => {
    const texte = rendre(null, 80);
    const valeur = fixture.nativeElement.querySelector('.bar__value') as HTMLElement;

    expect(valeur.textContent).toContain('Niveau non évalué');
    expect(valeur.textContent).not.toContain('0');
    expect(texte).toContain('cible 80');
  });

  it('affiche le niveau quand il est évalué', () => {
    const texte = rendre(62, 80);

    expect(texte).toContain('62');
    expect(texte).toContain('cible 80');
    expect(texte).not.toContain('Niveau non évalué');
  });

  it('ne remplit pas la barre d’une compétence non évaluée', () => {
    fixture.componentRef.setInput('level', null);
    fixture.componentRef.setInput('target', 80);
    fixture.detectChanges();

    expect(fixture.componentInstance.fill()).toBe(0);
  });
});
