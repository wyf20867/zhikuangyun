export function route(method, pattern, handler) {
  const keys = []
  const source = pattern
    .replace(/\/:([A-Za-z_][A-Za-z0-9_]*)/g, (_, key) => {
      keys.push(key)
      return '/([^/]+)'
    })
    .replace(/\//g, '\\/')
  return { method, re: new RegExp(`^${source}$`), keys, handler }
}

export function matchRoutes(routes, method, path) {
  for (const r of routes) {
    if (r.method !== method) continue
    const m = r.re.exec(path)
    if (!m) continue
    const params = {}
    r.keys.forEach((k, i) => {
      params[k] = decodeURIComponent(m[i + 1])
    })
    return { handler: r.handler, params }
  }
  return null
}
