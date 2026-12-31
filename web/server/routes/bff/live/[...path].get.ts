import http from 'node:http'

export default defineEventHandler((event) => {
  const { apiInternalUrl } = useRuntimeConfig(event)
  const apiPath = event.path.replace(/^\/bff\/live/, '/api/live')
  const target = new URL(apiPath, apiInternalUrl)

  const res = event.node.res
  res.writeHead(200, {
    'content-type': 'text/event-stream; charset=utf-8',
    'cache-control': 'no-cache, no-transform',
    'connection': 'keep-alive',
    'x-accel-buffering': 'no',
  })

  const upstreamReq = http.get(
    target,
    {
      headers: {
        accept: 'text/event-stream',
        cookie: getRequestHeader(event, 'cookie') ?? '',
      },
    },
    (upstreamRes) => {
      upstreamRes.on('data', (chunk) => {
        if (!res.writableEnded) {
          res.write(chunk)
        }
      })
      upstreamRes.on('end', () => {
        if (!res.writableEnded) {
          res.end()
        }
      })
    },
  )

  const cleanup = () => {
    upstreamReq.destroy()
    if (!res.writableEnded) {
      res.end()
    }
  }

  event.node.req.on('close', cleanup)
  res.on('close', cleanup)
  upstreamReq.on('error', () => {
    if (!res.writableEnded) {
      res.end()
    }
  })

  return new Promise<void>((resolve) => {
    res.on('close', resolve)
    event.node.req.on('close', resolve)
  })
})
