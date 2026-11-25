import test from 'node:test'
import assert from 'node:assert/strict'
import { authorizeUrl, needsRefresh, parseAuthRedirect, readStoredSession, sessionFromTokens, userIdFromToken } from '../src/authSession.ts'

const b64url = value => Buffer.from(JSON.stringify(value)).toString('base64url')
const token = sub => `${b64url({ alg: 'ES256' })}.${b64url({ sub, name: '한글 이름' })}.signature`
const NOW = 1_800_000_000

test('user id is read from the token payload, including non-ASCII payloads', () => {
  assert.equal(userIdFromToken(token('user-123')), 'user-123')
  assert.equal(userIdFromToken('not-a-token'), null)
  assert.equal(userIdFromToken('a.b.c'), null)
  assert.equal(userIdFromToken(`${b64url({})}.${b64url({ sub: '' })}.s`), null)
})

test('a successful login redirect becomes a session', () => {
  const hash = `#access_token=${token('u1')}&expires_at=${NOW + 3600}&expires_in=3600&refresh_token=r1&token_type=bearer`
  assert.deepEqual(parseAuthRedirect(hash, '', NOW), {
    kind: 'session',
    session: { access_token: token('u1'), refresh_token: 'r1', expires_at: NOW + 3600, user_id: 'u1' },
  })
})

test('expiry falls back to expires_in, then to one hour', () => {
  assert.equal(sessionFromTokens({ access_token: token('u'), refresh_token: 'r', expires_in: 120 }, NOW).expires_at, NOW + 120)
  assert.equal(sessionFromTokens({ access_token: token('u'), refresh_token: 'r' }, NOW).expires_at, NOW + 3600)
})

test('ordinary page anchors and plain visits are not treated as a login', () => {
  assert.deepEqual(parseAuthRedirect('', '', NOW), { kind: 'none' })
  assert.deepEqual(parseAuthRedirect('#results', '?utm_source=kakao', NOW), { kind: 'none' })
})

test('a cancelled or failed login reports an error, from either the hash or the query', () => {
  assert.deepEqual(parseAuthRedirect('', '?error=access_denied&error_description=User+cancelled', NOW), { kind: 'error', message: 'User cancelled' })
  assert.equal(parseAuthRedirect('#error=server_error', '', NOW).kind, 'error')
})

test('a redirect with a missing refresh token or unreadable token is an error, not a half session', () => {
  assert.equal(parseAuthRedirect(`#access_token=${token('u1')}`, '', NOW).kind, 'error')
  assert.equal(parseAuthRedirect('#access_token=garbage&refresh_token=r', '', NOW).kind, 'error')
})

test('tokens are refreshed from one minute before expiry', () => {
  const session = { access_token: 'a', refresh_token: 'r', user_id: 'u', expires_at: NOW + 3600 }
  assert.equal(needsRefresh(session, NOW), false)
  assert.equal(needsRefresh(session, NOW + 3539), false)
  assert.equal(needsRefresh(session, NOW + 3540), true)
  assert.equal(needsRefresh(session, NOW + 9999), true)
})

test('login starts at the Supabase authorize endpoint with the Kakao provider', () => {
  const url = new URL(authorizeUrl('https://abc.supabase.co/', 'https://eodigaji.example/app'))
  assert.equal(url.origin + url.pathname, 'https://abc.supabase.co/auth/v1/authorize')
  assert.equal(url.searchParams.get('provider'), 'kakao')
  assert.equal(url.searchParams.get('redirect_to'), 'https://eodigaji.example/app')
})

test('stored sessions survive a round trip and broken values mean logged out', () => {
  const session = { access_token: 'a', refresh_token: 'r', user_id: 'u', expires_at: NOW }
  assert.deepEqual(readStoredSession(JSON.stringify({ ...session, extra: 'ignored' })), session)
  for (const broken of [null, '', 'not json', '{}', JSON.stringify({ ...session, expires_at: 'soon' })]) assert.equal(readStoredSession(broken), null)
})
