import { defineConfig } from "vite";

// Let the browser fetch and parse the workspace alongside the session check.
// Importing it (and all authenticated reads) still requires a valid session.
export default defineConfig({
  plugins: [
    {
      name: "ezarch-workspace-preload",
      apply: "build",
      transformIndexHtml(_, ctx) {
        const workspace = Object.values(ctx.bundle ?? {}).find(
          (item) =>
            item.type === "chunk" && item.facadeModuleId?.endsWith("/main.tsx"),
        );
        if (!workspace || workspace.type !== "chunk") return [];
        return [...new Set([workspace.fileName, ...workspace.imports])]
          .filter(
            (file) => file.endsWith(".js") && file !== ctx.chunk?.fileName,
          )
          .map((file) => ({
            tag: "link",
            attrs: {
              rel: "modulepreload",
              href: "/" + file,
              crossorigin: "anonymous",
            },
            injectTo: "head" as const,
          }));
      },
    },
  ],
});
