const encoder = new TextEncoder()

export function sseResponse(events, signal, delay = 30) {
  let timer = null
  let index = 0
  let closed = false

  const stream = new ReadableStream({
    start(controller) {
      const finish = () => {
        if (closed) return
        closed = true
        if (timer) clearTimeout(timer)
        try {
          controller.enqueue(encoder.encode('data: [DONE]\n\n'))
        } catch (e) { /* already closed */ }
        try {
          controller.close()
        } catch (e) { /* already closed */ }
      }
      const push = () => {
        if (closed) return
        if (signal?.aborted) {
          finish()
          return
        }
        if (index >= events.length) {
          finish()
          return
        }
        const evt = events[index++]
        try {
          controller.enqueue(encoder.encode(`data: ${JSON.stringify(evt)}\n\n`))
        } catch (e) {
          finish()
          return
        }
        timer = setTimeout(push, delay)
      }
      if (signal) signal.addEventListener('abort', finish, { once: true })
      push()
    },
    cancel() {
      closed = true
      if (timer) clearTimeout(timer)
    },
  })

  return new Response(stream, {
    status: 200,
    headers: {
      'Content-Type': 'text/event-stream; charset=utf-8',
      'Cache-Control': 'no-cache',
      Connection: 'keep-alive',
      'X-Accel-Buffering': 'no',
    },
  })
}
