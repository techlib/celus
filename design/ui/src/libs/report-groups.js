import { echartPalette } from "@/libs/palettes";

const colors = [...echartPalette];

function groupColor(group) {
  if (group === null || group === 0) return undefined;
  return colors[group - 1];
}

export { groupColor };
