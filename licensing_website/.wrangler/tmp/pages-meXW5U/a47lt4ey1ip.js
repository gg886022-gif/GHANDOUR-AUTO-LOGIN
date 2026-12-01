// <define:__ROUTES__>
var define_ROUTES_default = {
  version: 1,
  include: ["/api/*", "/health"],
  exclude: []
};

// ../../../../OMARMA~1/AppData/Local/Temp/ghandour-cloudflare-tools/npm/node_modules/wrangler/templates/pages-dev-pipeline.ts
import worker from "C:\\Users\\omar mans\\Downloads\\1\\licensing_website\\.wrangler\\tmp\\pages-meXW5U\\functionsWorker-0.3516854585060335.mjs";
import { isRoutingRuleMatch } from "C:\\Users\\OMARMA~1\\AppData\\Local\\Temp\\ghandour-cloudflare-tools\\npm\\node_modules\\wrangler\\templates\\pages-dev-util.ts";
export * from "C:\\Users\\omar mans\\Downloads\\1\\licensing_website\\.wrangler\\tmp\\pages-meXW5U\\functionsWorker-0.3516854585060335.mjs";
var routes = define_ROUTES_default;
var pages_dev_pipeline_default = {
  fetch(request, env, context) {
    const { pathname } = new URL(request.url);
    for (const exclude of routes.exclude) {
      if (isRoutingRuleMatch(pathname, exclude)) {
        return env.ASSETS.fetch(request);
      }
    }
    for (const include of routes.include) {
      if (isRoutingRuleMatch(pathname, include)) {
        const workerAsHandler = worker;
        if (workerAsHandler.fetch === void 0) {
          throw new TypeError("Entry point missing `fetch` handler");
        }
        return workerAsHandler.fetch(request, env, context);
      }
    }
    return env.ASSETS.fetch(request);
  }
};
export {
  pages_dev_pipeline_default as default
};
//# sourceMappingURL=a47lt4ey1ip.js.map
