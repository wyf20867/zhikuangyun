/**
 * 智能问答流式运行的全局状态。
 *
 * 问题：Agent.vue 随路由切换会卸载，原来 onBeforeUnmount 里直接 abort()，
 *      导致用户切到别的页面再回来，回答变成「（已停止生成）」。
 * 做法：把「进行中」的状态提到模块级。组件卸载时不 abort，SSE 回调继续写
 *      liveRun.bot（同一个响应式对象）；重新挂载时把 liveRun.arr 接回画布，
 *      就能接着看到逐字输出和最终结果。
 *
 * sending / streaming 也放全局，避免旧组件实例的 finally 改不到新实例的状态。
 */
import { ref } from 'vue'

export const sending = ref(false)
export const streaming = ref(false)

export const liveRun = {
  active: false,
  controller: null,
  arr: null, // 提问时 messages.value 的数组引用
  bot: null, // 正在生成的消息（reactive 代理对象）
  mode: null,
  sessionId: null,
}

export function beginRun({ controller, arr, bot, mode, sessionId }) {
  liveRun.active = true
  liveRun.controller = controller
  liveRun.arr = arr
  liveRun.bot = bot
  liveRun.mode = mode
  liveRun.sessionId = sessionId
  sending.value = true
  streaming.value = true
}

export function endRun() {
  liveRun.active = false
  liveRun.controller = null
  liveRun.arr = null
  liveRun.bot = null
  sending.value = false
  streaming.value = false
}

// 后台仍在生成时，保存/会话一律按「发起提问时的桶」写，避免切页面后串到别的桶
export function runMessages(fallback) {
  return liveRun.active ? liveRun.arr : fallback
}

export function runMode(fallback) {
  return liveRun.active ? liveRun.mode : fallback
}
