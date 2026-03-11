const STATE_COLOR_MAP = {
  new: "default",
  preprocessing: "warning",
  preflight: "info",
  preflight_failed: "error",
  importing: "warning",
  imported: "success",
  import_failed: "error",
};

export function stateColor(state) {
  return STATE_COLOR_MAP[state] || "default";
}
