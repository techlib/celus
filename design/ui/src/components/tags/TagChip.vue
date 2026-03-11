<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<template>
  <!-- Keep a stable wrapper and use `activator="parent"` so the tooltip is anchored to the parent element. -->
  <span class="d-inline-flex tag-chip-wrapper">
    <TagChipSimple
      :tag="tag"
      v-bind="$attrs"
      @truncated="onTruncated"
    ></TagChipSimple>

    <v-tooltip
      v-if="showTooltip"
      activator="parent"
      location="bottom"
      max-width="600px"
    >
      <div v-if="truncated">
        <strong>{{ $t("labels.tag_class") }}</strong
        >: {{ tag.tag_class.name }}
      </div>
      <div v-if="showDescTooltip">
        <strong>{{ $t("labels.tag_description") }}</strong
        >: {{ tag.desc }}
      </div>
    </v-tooltip>
  </span>
</template>

<script>
import TagChipSimple from "@/components/tags/TagChipSimple";

export default {
  name: "TagChip",

  components: { TagChipSimple },

  props: {
    tag: { required: true, type: Object },
    hideTooltip: {
      default: false,
      type: Boolean,
    },
  },

  data() {
    return {
      truncated: false,
    };
  },

  computed: {
    showDescTooltip() {
      return this.tag.desc && !this.hideTooltip;
    },
    showTooltip() {
      return (
        this.showDescTooltip || (this.tag.tag_class?.name && this.truncated)
      );
    },
  },

  methods: {
    onTruncated(truncated) {
      this.truncated = truncated;
    },
  },
};
</script>

<style lang="scss" scoped>
.tag-chip-wrapper {
  min-width: 0;
  max-width: 100%;
}
</style>
