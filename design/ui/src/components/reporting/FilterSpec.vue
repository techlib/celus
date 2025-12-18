<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<template>
  <span>
    <span>{{ name }}</span
    >:
    <v-progress-circular
      v-if="loading"
      indeterminate
      size="16"
      color="disabled"
      width="1"
    ></v-progress-circular>
    <span
      v-else-if="valueType === 'text' && !showOrganizationValues"
      class="caption text-warning d-inline-flex flex-column"
    >
      <span>
        {{ $t("warnings.saved_without_current_organization") }}
      </span>
      <span class="d-block text-warning">
        {{ $t(organizationWarningDetailKey) }}
      </span>
    </span>
    <span v-else-if="valueType === 'text'" class="caption">{{ desc }}</span>
    <span v-else-if="valueType === 'tag'">
      <TagChip v-for="tag in values" :tag="tag" :key="tag.pk" small></TagChip>
    </span>
    <span v-else-if="valueType === 'tagClass'">
      <TagChip
        v-for="tagClass in values"
        :tag="tagClass"
        :key="tagClass.pk"
        small
        :show-class="false"
      ></TagChip>
    </span>
  </span>
</template>

<script>
import TagChip from "@/components/tags/TagChip.vue";
import { smartMonthRange } from "@/libs/dates";
import translators from "@/mixins/translators";
import { mapState } from "vuex";

export default {
  name: "FilterSpec",
  components: { TagChip },

  mixins: [translators],

  props: {
    fltr: { type: Object },
  },

  data() {
    return {
      values: null,
      loading: false,
      valueType: "text",
    };
  },

  computed: {
    ...mapState({
      organizations: "organizations",
    }),
    name() {
      // the following is a special case for title tags when object from FlexiTableEditor is used
      if (this.fltr.dimension?.ref === "tag__target") {
        return this.$t("labels.title");
      }
      return this.fltr.dimension.getName(this.$i18n);
    },
    isOrganizationFilter() {
      return this.fltr?.dimension?.ref === "organization";
    },
    organizationValues() {
      return Array.isArray(this.fltr?.values) ? this.fltr.values : [];
    },
    organizationsReady() {
      return !!(this.organizations && Object.keys(this.organizations).length);
    },
    hasAnyVisibleOrganizationInFilter() {
      return (
        this.isOrganizationFilter &&
        this.organizationsReady &&
        this.organizationValues.some((pk) => !!this.organizations[pk])
      );
    },
    showOrganizationValues() {
      return !this.showOrganizationWarning;
    },
    showOrganizationWarning() {
      return (
        this.isOrganizationFilter &&
        this.organizationsReady &&
        this.organizationValues.some((pk) => !this.organizations[pk])
      );
    },
    organizationWarningDetailKey() {
      return this.hasAnyVisibleOrganizationInFilter
        ? "warnings.organization_filter_pruned_detail_limited"
        : "warnings.saved_without_current_organization_detail";
    },
    desc() {
      if (this.valueType === "text") {
        if (this.values) {
          // these are values translated during the component's mounted() hook
          return this.values.join(", ");
        } else if (this.fltr.values) {
          return this.fltr.values.join(", ");
        } else if (this.fltr.start || this.fltr.end) {
          return smartMonthRange(this.fltr);
        }
      }
      return "-";
    },
    locale() {
      return this.$i18n?.locale || "en";
    },
  },

  async mounted() {
    this.loading = true;

    let translator = null;
    let toTranslate = [];
    // tag__target is a special case for title tags when object from FlexiTableEditor is used
    // it is encoded differently in saved objects. Here we handle both cases.
    if (this.fltr.values && this.fltr.dimension?.ref !== "tag__target") {
      translator = this.getTranslator(this.fltr.dimension);
      toTranslate = this.fltr.values;
      if (translator) {
        await translator.prepareTranslation(toTranslate);
        this.values = toTranslate
          .map((item) =>
            translator.translateKeyToString(item, this.$i18n.locale),
          )
          .filter((v) => !!v);
      }
    } else if (
      this.fltr.tag_ids ||
      this.fltr.tag_class_ids ||
      this.fltr.dimension?.ref === "tag__target"
    ) {
      // tags and tag classes get translated into objects, not strings
      const tagIds =
        this.fltr.dimension?.ref === "tag__target"
          ? this.fltr.values
          : this.fltr.tag_ids;
      translator = tagIds ? this.translators.tag : this.translators.tagClass;
      toTranslate = tagIds ?? this.fltr.tag_class_ids;
      this.valueType = tagIds ? "tag" : "tagClass";
      await translator.prepareTranslation(toTranslate);
      this.values = toTranslate.map((item) =>
        translator.translateKey(item, this.locale),
      );
    }

    this.loading = false;
  },
};
</script>
