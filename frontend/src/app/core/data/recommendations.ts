import { TrainingFormat } from '../models';

/**
 * Recommandation de formats selon la nature de la compétence.
 * Sera fournie par le backend ; ici, règle déterministe et explicable.
 */
export function formatsForSkill(code: string): TrainingFormat[] {
  const value = code.toLowerCase();
  if (value.includes('docker') || value.includes('cicd') || value.includes('kubernetes')) {
    return ['PRACTICAL', 'PROJECT', 'SIMULATION', 'MULTIMEDIA'];
  }
  if (value.includes('test')) {
    return ['INTERACTIVE', 'PRACTICAL', 'PROJECT', 'MULTIMEDIA'];
  }
  if (value.includes('angular') || value.includes('typescript') || value.includes('front')) {
    return ['PROJECT', 'MULTIMEDIA', 'INTERACTIVE', 'AI_TUTORED'];
  }
  if (value.includes('git')) {
    return ['MULTIMEDIA', 'INTERACTIVE', 'PRACTICAL'];
  }
  if (value.includes('audit') || value.includes('qualit')) {
    return ['PROJECT', 'SIMULATION', 'MULTIMEDIA'];
  }
  return ['MULTIMEDIA', 'INTERACTIVE', 'PRACTICAL', 'PROJECT', 'SIMULATION', 'AI_TUTORED', 'COLLABORATIVE'];
}
