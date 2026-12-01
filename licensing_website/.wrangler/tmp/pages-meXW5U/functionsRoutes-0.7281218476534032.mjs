import { onRequest as __api___path___js_onRequest } from "C:\\Users\\omar mans\\Downloads\\1\\licensing_website\\functions\\api\\[[path]].js"
import { onRequestGet as __health_js_onRequestGet } from "C:\\Users\\omar mans\\Downloads\\1\\licensing_website\\functions\\health.js"

export const routes = [
    {
      routePath: "/api/:path*",
      mountPath: "/api",
      method: "",
      middlewares: [],
      modules: [__api___path___js_onRequest],
    },
  {
      routePath: "/health",
      mountPath: "/",
      method: "GET",
      middlewares: [],
      modules: [__health_js_onRequestGet],
    },
  ]