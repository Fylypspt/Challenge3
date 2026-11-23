// Small helpers to talk to FastAPI. They throw an HttpError when the answer is not ok.

export class HttpError extends Error {
  /**
   * @param {number} status
   * @param {string} message
   */
  constructor(status, message) {
    super(message)
    this.status = status
  }
}

/** @param {Response} response */
async function readResponse(response) {
  /** @type {any} */
  let data = null
  try {
    data = await response.json()
  } catch {
    data = null
  }
  if (!response.ok) {
    const detail = typeof data?.detail === 'string' ? data.detail : `The server answered ${response.status}`
    throw new HttpError(response.status, detail)
  }
  return data
}

/** @param {string} path */
export async function getJson(path) {
  return readResponse(await fetch(path))
}

/**
 * @param {string} path
 * @param {unknown} [body]
 */
export async function postJson(path, body) {
  const response = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  return readResponse(response)
}

/**
 * @param {string} path
 * @param {unknown} body
 */
export async function putJson(path, body) {
  const response = await fetch(path, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  return readResponse(response)
}
