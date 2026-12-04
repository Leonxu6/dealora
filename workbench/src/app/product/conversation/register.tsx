// The cards the product adds to the conversation, claimed by directive name.
// Imported once by the product shell for its side effect.

import { registry } from '@/contrib/registry'
import { TRANSCRIPT_DIRECTIVE_AREA, type TranscriptDirectiveContribution } from '@/lib/transcript-directives'

import { DecisionDirective, ReportDirective } from './cards'

registry.registerMany([
  {
    id: 'product.report-card',
    area: TRANSCRIPT_DIRECTIVE_AREA,
    data: {
      name: 'report',
      render: ({ attrs }) => <ReportDirective attrs={attrs} />
    } satisfies TranscriptDirectiveContribution
  },
  {
    id: 'product.decision-card',
    area: TRANSCRIPT_DIRECTIVE_AREA,
    data: {
      name: 'decision',
      render: ({ attrs }) => <DecisionDirective attrs={attrs} />
    } satisfies TranscriptDirectiveContribution
  }
])
