import { API_PREFIX, codeFail, fail } from './core'
import { matchRoutes } from './router'
import { businessRoutes } from './business'
import { business2Routes } from './business2'
import { agentRoutes } from './agent'
import { evalFlowRoutes } from './evalflow'
import { modelRoutes } from './model'
import { mcpRoutes } from './mcp'

const ROUTES = [
  ...businessRoutes,
  ...business2Routes,
  ...agentRoutes,
  ...evalFlowRoutes,
  ...modelRoutes,
  ...mcpRoutes,
]

function jsonResponse(status, body) {
  if (body === null || body === undefined) {
    return new Response(null, { status })
  }
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json; charset=utf-8' },
  })
}

async function parseBody(input, init) {
  const raw = init && Object.prototype.hasOwnProperty.call(init, 'body') ? init.body : undefined
  if (raw === undefined || raw === null) {
    if (typeof Request !== 'undefined' && input instanceof Request && input.method !== 'GET' && input.method !== 'HEAD') {
      try {
        const ct = input.headers.get('content-type') || ''
        const copy = input.clone()
        if (ct.includes('multipart/form-data')) return await copy.formData()
        const text = await copy.text()
        if (!text) return null
        if (ct.includes('application/json')) return JSON.parse(text)
        try { return JSON.parse(text) } catch (e) { return text }
      } catch (e) {
        return null
      }
    }
    return null
  }
  if (typeof FormData !== 'undefined' && raw instanceof FormData) return raw
  if (typeof URLSearchParams !== 'undefined' && raw instanceof URLSearchParams) {
    return Object.fromEntries(raw.entries())
  }
  if (typeof Blob !== 'undefined' && raw instanceof Blob) {
    const text = await raw.text()
    try { return JSON.parse(text) } catch (e) { return text }
  }
  if (typeof raw === 'string') {
    if (!raw) return null
    try { return JSON.parse(raw) } catch (e) { return raw }
  }
  return raw
}

function methodOf(input, init) {
  if (init && init.method) return String(init.method).toUpperCase()
  if (typeof Request !== 'undefined' && input instanceof Request) return input.method.toUpperCase()
  return 'GET'
}

function urlOf(input) {
  const raw = typeof input === 'string' ? input : input?.url
  if (!raw) return null
  try {
    return new URL(raw, window.location.href)
  } catch (e) {
    return null
  }
}

export function installMockApi() {
  if (window.__ZK_MOCK_INSTALLED__) return
  window.__ZK_MOCK_INSTALLED__ = true
  window.__ZK_MOCK_ROUTES__ = ROUTES.length
  const originalFetch = window.fetch ? window.fetch.bind(window) : null

  window.fetch = async function mockFetch(input, init) {
    const url = urlOf(input)
    if (!url || !url.pathname.startsWith(API_PREFIX)) {
      if (originalFetch) return originalFetch(input, init)
      throw new Error('fetch 不可用')
    }
    const method = methodOf(input, init)
    const path = url.pathname.slice(API_PREFIX.length) || '/'
    const query = Object.fromEntries(url.searchParams.entries())
    let body = null
    try {
      body = await parseBody(input, init)
    } catch (e) {
      body = null
    }
    const signal = init?.signal || (typeof Request !== 'undefined' && input instanceof Request ? input.signal : undefined)

    try {
      const matched = matchRoutes(ROUTES, method, path)
      if (!matched) {
        const miss = method === 'GET' ? codeFail(`演示接口未实现：GET ${path}`, 1) : fail(404, 'Not Found')
        return jsonResponse(miss.status, miss.body)
      }
      const result = await matched.handler({
        params: matched.params,
        query,
        body,
        method,
        path,
        url,
        input,
        init,
        signal,
      })
      if (result instanceof Response) return result
      if (result && typeof result === 'object' && 'status' in result) {
        return jsonResponse(result.status, result.body)
      }
      return jsonResponse(200, result)
    } catch (err) {
      console.error('[mock] 处理失败', method, path, err)
      return jsonResponse(500, { detail: `演示 Mock 处理失败：${err?.message || err}` })
    }
  }
}
