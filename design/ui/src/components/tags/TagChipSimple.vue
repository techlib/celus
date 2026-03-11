<template>
  <v-chip
    :size="small ? 'small' : 'default'"
    :key="tag.pk"
    :color="tag.bg_color"
    variant="flat"
    class="pt-0 tag-chip"
    :class="{
      'tag-class-chip': showClass,
      'tag-chip--truncate': truncate,
      'tag-empty': !text && !showClass,
    }"
    :closable="removable"
    :to="to"
    @click:close="close"
  >
    <v-icon
      size="x-small"
      class="mr-2 tag-chip-icon"
      v-if="!hideIcon && !showClass"
      >fa fa-tag</v-icon
    >
    <span
      v-if="showClass"
      :style="{
        backgroundColor: classBgColor,
        color: classTextColor,
      }"
      class="chip-class"
      :class="{ small: small }"
      ><span class="chip-class-text" ref="chipTruncatedClass">{{
        tag.tag_class.name
      }}</span></span
    >
    <span class="tag-chip-text">
      {{ text }}
    </span>
  </v-chip>
</template>

<script>
import color from "color";

export default {
  name: "TagChipSimple",

  emits: ["truncated"],

  props: {
    tag: { required: true, type: Object },
    showClass: {
      default: false,
      type: Boolean,
    },
    hideIcon: {
      default: false,
      type: Boolean,
    },
    small: {
      default: false,
      type: Boolean,
    },
    truncate: {
      default: false,
      type: Boolean,
    },
    removable: {
      // if given an icon for removing the tag will be show and the component
      // will emit a "remove" event
      default: false,
      type: Boolean,
    },
    disabled: {
      default: false,
      type: Boolean,
    },
    link: {
      // should the chip be a clickable link pointing to filtered list of
      // tagged items
      default: false,
      type: Boolean,
    },
  },

  data() {
    return {
      classTruncated: false,
    };
  },

  computed: {
    text() {
      return this.tag.name;
    },
    color() {
      if (this.tag.bg_color === "#FFFFFF") {
        return this.tag.text_color;
      }
      return this.tag.bg_color;
    },
    outlined() {
      return this.tag.bg_color === "#FFFFFF";
    },
    classBgColor() {
      // class colors are reversed from normal colors
      let bgc = null;
      let txc = null;
      bgc = color(this.tag.text_color);
      txc = color(this.tag.bg_color);
      if (
        txc.contrast(bgc) < 8 &&
        txc.contrast(bgc) < txc.contrast(color("#FFFFFF"))
      ) {
        return "#FFFFFF";
      }
      return this.tag.text_color;
    },
    classTextColor() {
      const bgc = color(this.classBgColor);
      const txc = color(this.tag.bg_color);
      if (
        txc.contrast(bgc) < 8 &&
        bgc.contrast(txc) < bgc.contrast(color("#FFFFFF"))
      ) {
        return "#FFFFFF";
      } else {
        return this.tag.bg_color;
      }
    },
    to() {
      if (this.link) {
        switch (this.tag.tag_class.scope) {
          case "title":
            return {
              name: "title-list",
              query: {
                tags: this.tag.pk,
              },
            };
          case "organization":
            return {
              name: "organization-list",
              query: {
                tags: this.tag.pk,
              },
            };
          case "platform":
            return {
              name: "platform-list",
              query: {
                tags: this.tag.pk,
              },
            };
        }
      }
      return null;
    },
  },

  methods: {
    close() {
      this.$emit("remove", {
        tagId: this.tag.pk,
      });
    },
    // Detect whether the class name text is truncated and emit the result so the parent can show a tooltip only when needed.
    checkTruncation() {
      const el = this.$refs.chipTruncatedClass;
      if (!el) {
        this.classTruncated = false;
        this.$emit("truncated", false);
        return;
      }
      const truncated = el.scrollWidth > el.clientWidth;
      this.classTruncated = truncated;
      this.$emit("truncated", truncated);
    },
  },

  mounted() {
    this.$nextTick(() => {
      this.checkTruncation();
    });
  },
};
</script>

<style lang="scss" scoped>
.tag-chip {
  display: inline-block;
  height: auto;
  width: auto;
  min-width: 0;
  max-width: max-content;
}

.tag-chip:deep(.v-chip__content) {
  align-items: center;
  hyphens: auto;
  max-width: 100%;
  min-width: 0;
  padding: 0;
  white-space: normal;
  word-break: normal;
}

.tag-chip--truncate {
  align-items: center;
  display: flex;
  flex: 0 1 auto;
  max-width: 100%;
  overflow: hidden;
}

.v-chip.tag-empty {
  padding: 2.5px 10px 2.5px 12px !important;
}

.tag-chip--truncate:deep(.v-chip__content),
.tag-chip--truncate .tag-chip-text {
  flex: 1 1 auto;
  overflow: hidden;
  white-space: nowrap;
}

.tag-chip--truncate .tag-chip-text {
  max-width: 100%;
  min-width: 0;
  text-overflow: ellipsis;
}

.tag-class-chip {
  padding: 0 12px 0 0;
}

.tag-chip-icon {
  align-self: center;
}

.chip-class {
  align-items: center;
  align-self: stretch;
  border-radius: 14px 0 0 14px;
  display: flex;
  font-size: 80%;
  margin-right: 8px;
  max-width: 92px;
  opacity: 0.9;
  padding: 2px 8px 2px 10px;

  &.small {
    padding: 2px 8px 2px 7px;
  }
}

.chip-class-text {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tag-chip-text {
  display: inline-block;
  min-width: 0;
  padding: 2px 0;
}

.chip-class + .tag-chip-text,
.tag-chip-icon + .tag-chip-text {
  padding-left: 0;
}
</style>
