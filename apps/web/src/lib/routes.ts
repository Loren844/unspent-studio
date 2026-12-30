/** Projects are named in the query string: a static export has no dynamic routes. */
const withProject = (path: string, projectId: string) =>
  `${path}?project=${encodeURIComponent(projectId)}`;

export const routes = {
  home: "/",
  models3d: "/models3d/",
  model3d: (modelId: string) => `/models3d/studio/?model=${encodeURIComponent(modelId)}`,
  voices: "/voice/",
  storyboard: (projectId: string, sceneId?: string | null) =>
    withProject("/storyboard/", projectId) + (sceneId ? `&scene=${sceneId}` : ""),
  voice: (projectId: string) => withProject("/voice/", projectId),
  render: (projectId: string) => withProject("/render/", projectId),
};
