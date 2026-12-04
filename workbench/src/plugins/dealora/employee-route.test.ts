// The employee's requests carry the route the host lists for her: the Mac app
// knows her gateway as a remote connection, and once it has saved it, every
// browser on the machine knows two gateways and refuses a bare profile name.
import { afterEach, describe, expect, it, vi } from 'vitest'

const sdk = vi.hoisted(() => ({
  host: { profileRoutes: vi.fn(), requestProfile: vi.fn(async () => ({})) },
  useQuery: vi.fn()
}))

vi.mock('@hermes/plugin-sdk', () => sdk)

const remote = {
  connectionId: '127-0-0-1-9120',
  mode: 'remote' as const,
  primary: true as const,
  profile: 'dora',
  targetProfile: 'dora'
}

async function freshApi() {
  vi.resetModules()

  return import('./api')
}

afterEach(() => {
  vi.clearAllMocks()
  sdk.host.profileRoutes.mockReset()
})

describe("where the employee's requests go", () => {
  it('takes the route the Mac app hands out for a remote gateway, asked for once', async () => {
    sdk.host.profileRoutes.mockResolvedValue([{ ...remote, profile: 'default', targetProfile: 'default' }, remote])
    const api = await freshApi()

    await api.call('board')
    await api.call('board', { day: '2026-12-04' })

    expect(sdk.host.requestProfile).toHaveBeenNthCalledWith(1, remote, 'plugin.dealora.board', {})
    expect(sdk.host.requestProfile).toHaveBeenNthCalledWith(2, remote, 'plugin.dealora.board', { day: '2026-12-04' })
    expect(sdk.host.profileRoutes).toHaveBeenCalledTimes(1)
  })

  it('takes the local route a browser lists, and the name where nothing routes', async () => {
    const local = { connectionId: 'local', mode: 'local' as const, profile: 'dora', targetProfile: 'dora' }
    sdk.host.profileRoutes.mockResolvedValue([local])
    let api = await freshApi()
    await api.call('board')
    await api.call('board')
    expect(sdk.host.requestProfile).toHaveBeenLastCalledWith(local, 'plugin.dealora.board', {})
    expect(sdk.host.profileRoutes).toHaveBeenCalledTimes(1)

    sdk.host.profileRoutes.mockRejectedValue(new Error('Hermes Desktop connection routing unavailable'))
    api = await freshApi()
    await api.call('board')
    expect(sdk.host.requestProfile).toHaveBeenLastCalledWith('dora', 'plugin.dealora.board', {})
  })

  it('asks again while her profile is not listed yet', async () => {
    sdk.host.profileRoutes.mockResolvedValueOnce([]).mockResolvedValue([remote])
    const api = await freshApi()

    await api.call('board')
    expect(sdk.host.requestProfile).toHaveBeenLastCalledWith('dora', 'plugin.dealora.board', {})

    await api.call('board')
    expect(sdk.host.requestProfile).toHaveBeenLastCalledWith(remote, 'plugin.dealora.board', {})
  })
})
