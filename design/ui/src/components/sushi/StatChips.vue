<template>
  <span class="d-flex flex-wrap ga-1">
    <v-chip
      v-for="k in statKeys"
      :key="k"
      :color="chipColor[k]"
      size="small"
      label
    >
      {{ stats[k] }} {{ k.replace(/_/g, " ") }}
    </v-chip>
  </span>
</template>

<script>
export default {
  name: "StatChips",

  props: {
    stats: { type: Object, default: () => ({}) },
  },

  computed: {
    statKeys() {
      return [
        "added",
        "diff_updated",
        "skipped",
        "diff_skipped",
        "error",
        "empty_customer_id",
        "duplicates_skipped",
      ].filter((k) => this.stats[k]);
    },
    chipColor() {
      return {
        added: "success",
        diff_updated: "warning",
        skipped: "default",
        diff_skipped: "error",
        error: "error",
        empty_customer_id: "default",
        duplicates_skipped: "error",
      };
    },
  },
};
</script>
