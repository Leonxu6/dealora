// The cards the product adds to the conversation, claimed by directive name.
// Imported once by the product shell for its side effect.

import { registry } from '@/contrib/registry'
import { TRANSCRIPT_DIRECTIVE_AREA, type TranscriptDirectiveContribution } from '@/lib/transcript-directives'
import { isProductShell } from '@/store/windows'

import { DecisionDirective, JobDirective, ReportDirective } from './cards'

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

// The workbench plugin draws its own card for a job. In the product shell ours
// takes its place (a lower order wins the claim); the developer view keeps the plugin's.
if (isProductShell()) {
  registry.register({
    id: 'product.job-card',
    area: TRANSCRIPT_DIRECTIVE_AREA,
    order: -10,
    data: {
      name: 'task',
      render: ({ attrs }) => <JobDirective attrs={attrs} />
    } satisfies TranscriptDirectiveContribution
  })
}
