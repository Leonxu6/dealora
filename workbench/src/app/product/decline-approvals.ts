// Nobody in the product approves a command: the boss is never shown the card.
// Anything that asks is declined the moment it arrives, so the employee is
// told "no" and carries on another way instead of waiting out the timeout.

import { $gateway } from '@/store/gateway'
import { $approvalRequests, answerApproval, clearApprovalRequest } from '@/store/prompts'

/** Start declining; returns the function that stops it. */
export function declineApprovals(): () => void {
  const declined = new Set<string>()

  return $approvalRequests.subscribe(requests => {
    for (const request of Object.values(requests)) {
      const id = request?.requestId ?? request?.serverRequestId

      if (!request || !id || declined.has(id)) {
        continue
      }

      declined.add(id)
      void answerApproval($gateway.get(), request, 'deny')
        .then(() => clearApprovalRequest(request.sessionId, request.requestId))
        // Not delivered (the connection dropped): leave it to be declined when it is asked again.
        .catch(() => declined.delete(id))
    }
  })
}
