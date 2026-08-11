import type { TFunction } from 'i18next'
import type { Transformation } from '@/lib/types/transformations'

type BuiltinTransformationKey =
  | 'paperAnalysis'
  | 'keyInsights'
  | 'denseSummary'
  | 'reflectionQuestions'
  | 'tableOfContents'
  | 'simpleSummary'

const BUILTIN_TRANSFORMATION_KEYS: Record<string, BuiltinTransformationKey> = {
  'Analyze Paper': 'paperAnalysis',
  'Paper Analysis': 'paperAnalysis',
  'Key Insights': 'keyInsights',
  'Dense Summary': 'denseSummary',
  Reflections: 'reflectionQuestions',
  'Reflection Questions': 'reflectionQuestions',
  'Table of Contents': 'tableOfContents',
  'Simple Summary': 'simpleSummary',
}

export function getLocalizedTransformationTitle(
  transformation: Pick<Transformation, 'name' | 'title'>,
  t: TFunction
): string {
  const key = BUILTIN_TRANSFORMATION_KEYS[transformation.name]
    ?? BUILTIN_TRANSFORMATION_KEYS[transformation.title]

  const localizedTitles: Record<BuiltinTransformationKey, string> = {
    paperAnalysis: t('transformations.builtins.paperAnalysis'),
    keyInsights: t('transformations.builtins.keyInsights'),
    denseSummary: t('transformations.builtins.denseSummary'),
    reflectionQuestions: t('transformations.builtins.reflectionQuestions'),
    tableOfContents: t('transformations.builtins.tableOfContents'),
    simpleSummary: t('transformations.builtins.simpleSummary'),
  }

  return key
    ? localizedTitles[key]
    : transformation.title || transformation.name
}
