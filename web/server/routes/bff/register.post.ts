export default defineEventHandler(async (event) => {
  const body = await readBody<{ email?: string, full_name?: string, password?: string }>(event)

  const reg = await callApi(event, '/api/auth/register', {
    method: 'POST',
    body,
  })

  if (reg.status !== 201) {
    setResponseStatus(event, reg.status)
    return reg.data ?? null
  }

  const login = await callApi(event, '/api/auth/login', {
    method: 'POST',
    body: { email: body?.email, password: body?.password },
  })

  if (login.status !== 201) {
    setResponseStatus(event, 201)
    return { user: null, loginFailed: true }
  }

  setResponseStatus(event, 201)
  return { user: login.data, loginFailed: false }
})
