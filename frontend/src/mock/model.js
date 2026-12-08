import { state, persist, ok, fail, num, str, nextSeq, nowIso } from './core'
import { route } from './router'

function providerOut(p) {
  return {
    id: p.id,
    name: p.name,
    vendor: p.vendor,
    model: p.model,
    base_url: p.base_url,
    key_saved: !!str(p.api_key),
    is_default: !!num(p.is_default),
    enabled: !!num(p.enabled, 1),
    created_at: p.created_at ?? null,
  }
}

function sortedProviders() {
  return [...(state.t_model_provider || [])]
    .sort((a, b) => num(b.is_default) - num(a.is_default) || num(a.id) - num(b.id))
}

export const modelRoutes = [
  route('GET', '/model-service/providers', () => {
    const list = sortedProviders().map(providerOut)
    const def = list.find((p) => p.is_default)
    return ok({
      total: list.length,
      list,
      default_model: def ? `${def.name} · ${def.model}` : null,
    })
  }),

  route('POST', '/model-service/providers', (ctx) => {
    const b = ctx.body || {}
    if (!b.name || !b.model || !b.base_url) return fail(400, '名称、模型与接口地址不能为空')
    const row = {
      id: nextSeq('provider'),
      name: b.name,
      vendor: b.vendor || 'deepseek',
      model: b.model,
      base_url: b.base_url,
      api_key: b.api_key || 'sk-demo-REDACTED',
      is_default: b.is_default ? 1 : 0,
      enabled: 1,
      created_at: nowIso(),
      updated_at: nowIso(),
    }
    if (!state.t_model_provider.length || row.is_default) {
      for (const p of state.t_model_provider) p.is_default = 0
      row.is_default = 1
    }
    state.t_model_provider.push(row)
    persist()
    return ok(providerOut(row), '模型服务已新增')
  }),

  route('PUT', '/model-service/providers/:id', (ctx) => {
    const p = (state.t_model_provider || []).find((x) => num(x.id) === num(ctx.params.id))
    if (!p) return fail(404, '模型服务不存在')
    const b = ctx.body || {}
    for (const k of ['name', 'vendor', 'model', 'base_url']) {
      if (b[k] !== undefined) p[k] = b[k]
    }
    if (b.api_key) p.api_key = b.api_key
    if (b.is_default !== undefined) {
      if (b.is_default) {
        for (const x of state.t_model_provider) x.is_default = 0
        p.is_default = 1
      } else {
        p.is_default = 0
      }
    }
    p.updated_at = nowIso()
    persist()
    return ok(providerOut(p), '已保存')
  }),

  route('DELETE', '/model-service/providers/:id', (ctx) => {
    const idx = (state.t_model_provider || []).findIndex((x) => num(x.id) === num(ctx.params.id))
    if (idx < 0) return fail(404, '模型服务不存在')
    state.t_model_provider.splice(idx, 1)
    if (!state.t_model_provider.some((p) => num(p.is_default)) && state.t_model_provider.length) {
      state.t_model_provider[0].is_default = 1
    }
    persist()
    return ok({ id: num(ctx.params.id) })
  }),

  route('POST', '/model-service/providers/:id/default', (ctx) => {
    const p = (state.t_model_provider || []).find((x) => num(x.id) === num(ctx.params.id))
    if (!p) return fail(404, '模型服务不存在')
    for (const x of state.t_model_provider) x.is_default = 0
    p.is_default = 1
    p.updated_at = nowIso()
    persist()
    return ok(providerOut(p), '已设为默认模型')
  }),

  route('POST', '/model-service/providers/:id/test', (ctx) => {
    const p = (state.t_model_provider || []).find((x) => num(x.id) === num(ctx.params.id))
    if (!p) return fail(404, '模型服务不存在')
    return ok({ status: 'ok', model: p.model }, '连接成功')
  }),

  route('GET', '/model-service/vendors', () => ok({
    list: {
      deepseek: { name: 'DeepSeek', base_url: 'https://api.deepseek.com/v1', model: 'deepseek-chat' },
      dashscope: { name: '通义千问', base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1', model: 'qwen3.8-flash' },
    },
  })),

  route('GET', '/model-service/settings', () => {
    let s = (state.t_agent_setting || [])[0]
    if (!s) {
      s = {
        id: 1,
        agent_name: '智矿云学习助手',
        system_prompt: '你是「智矿云」平台的 AI 学习助手，优先给出结论与真实引用，不编造条号和数据。',
        temperature: 0.3,
        retrieval_enabled: 1,
        top_k: 3,
        updated_at: nowIso(),
      }
      state.t_agent_setting = [s]
      persist()
    }
    return ok({
      agent_name: s.agent_name,
      system_prompt: s.system_prompt,
      temperature: num(s.temperature, 0.3),
      retrieval_enabled: !!num(s.retrieval_enabled, 1),
      top_k: num(s.top_k, 3),
    })
  }),

  route('PUT', '/model-service/settings', (ctx) => {
    const s = (state.t_agent_setting || [])[0]
    if (!s) return fail(500, '配置不存在')
    const b = ctx.body || {}
    if (b.agent_name !== undefined) s.agent_name = b.agent_name
    if (b.system_prompt !== undefined) s.system_prompt = b.system_prompt
    if (b.temperature !== undefined) s.temperature = num(b.temperature, 0.3)
    if (b.retrieval_enabled !== undefined) s.retrieval_enabled = b.retrieval_enabled ? 1 : 0
    if (b.top_k !== undefined) s.top_k = num(b.top_k, 3)
    s.updated_at = nowIso()
    persist()
    return ok({ id: s.id }, '编排配置已保存')
  }),
]
