<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<i18n lang="yaml" src="@/locales/dialog.yaml"></i18n>

<i18n lang="yaml" src="@/locales/reporting.yaml"></i18n>

<template>
  <v-dialog v-model="show" max-width="640px">
    <ReportNamingWidget
      :loading="justCopying"
      :name="newTitle"
      :description="report.description"
      v-model:ownership-type="ownershipType"
      @cancel="show = false"
      @update="copyReport"
      :copyReport="true"
      :reportAccess="this.report.accessLevel"
      :createdOrg="this.report.ownerOrganization"
    >
      <template #top>
        <span v-text="$t('original_title')"></span>:
        <span class="font-weight-light" v-text="report.name"></span>
      </template>
    </ReportNamingWidget>
  </v-dialog>
</template>

<script>
import ReportNamingWidget from "@/components/reporting/ReportNamingWidget.vue";
import formRulesMixin from "@/mixins/formRulesMixin";
import cloneDeep from "lodash/cloneDeep";
import { mapState } from "vuex";

export default {
  name: "CopyReportDialog",

  mixins: [formRulesMixin],

  components: { ReportNamingWidget },

  props: {
    modelValue: { required: true, type: Boolean },
    report: { required: true, type: Object },
  },

  data() {
    return {
      show: this.modelValue,
      newTitle: this.report.name,
      ownershipType: "user",
      justCopying: false,
      valid: false,
    };
  },

  computed: {
    ...mapState(["user", "organizations"]),
  },
  methods: {
    pruneOrganizationFilterToAccessible(report) {
      const orgMap = this.organizations;
      if (!orgMap || !Object.keys(orgMap).length) {
        return;
      }
      if (!Array.isArray(report?.filters)) {
        return;
      }

      report.filters = report.filters.filter((fltr) => {
        if (fltr?.dimension?.ref !== "organization") {
          return true;
        }
        if (!Array.isArray(fltr.values)) {
          return true;
        }
        const pruned = fltr.values.filter((pk) => !!orgMap[pk]);
        if (pruned.length === 0) {
          return false;
        }
        fltr.values = pruned;
        return true;
      });
    },
    async copyReport({ title, description, access }) {
      this.justCopying = true;
      let newReport = cloneDeep(this.report);
      newReport.pk = null;
      newReport.name = title;
      newReport.description = description;
      newReport.owner = access.owner;
      newReport.ownerOrganization = access.owner_organization;
      this.pruneOrganizationFilterToAccessible(newReport);
      try {
        await newReport.save();
        this.$emit("copySuccess", newReport);
      } catch (error) {
        this.$emit("error", error);
      } finally {
        this.justCopying = false;
      }
    },
  },

  watch: {
    modelValue() {
      this.show = this.modelValue;
    },
    show() {
      this.$emit("update:modelValue", this.show);
    },
    report() {
      this.newTitle = this.report.name;
    },
  },
};
</script>
