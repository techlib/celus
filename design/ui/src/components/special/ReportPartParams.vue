<template>
  <span class="report-part-params d-flex flex-wrap align-start">
    <span class="px-2 font-weight-light text-break"
      >metric={{ definition.metric || "*" }}</span
    >
    <span class="px-2 font-weight-light d-flex flex-wrap align-start min-w-0">
      <span
        v-for="(value, name, index) in definition.filters"
        class="me-2 mb-1 text-break"
        :style="{ color: palette[index % palette.length] }"
        :key="name"
      >
        {{ name }}={{ formatValue(value) }}
      </span>
    </span>
  </span>
</template>

<script>
export default {
  name: "ReportPartParams",
  props: {
    definition: { type: Object, required: true },
  },

  methods: {
    formatValue(value) {
      return Array.isArray(value) ? value.join(", ") : String(value);
    },
  },

  data() {
    return {
      palette: [
        "#009900",
        "#990099",
        "#0080FF",
        "#FF0080",
        "#000099",
        "#8000FF",
      ],
    };
  },
};
</script>
