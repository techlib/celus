<i18n lang="yaml" src="@/locales/dialog.yaml"></i18n>
<i18n lang="yaml" src="@/locales/common.yaml"></i18n>
<i18n lang="yaml" src="@/locales/reporting.yaml"></i18n>

<template>
  <v-form v-model="valid" @submit.prevent="update()">
    <v-card class="pa-4">
      <v-card-title>{{ titleTextComputed }}</v-card-title>
      <v-card-text>
        <slot name="top"></slot>
        <v-text-field
          v-model="newTitle"
          :label="inputLabelComputed"
          class="mt-6"
          :rules="[rules.required]"
          ref="title"
        ></v-text-field>
        <v-textarea
          v-model="newDescription"
          :label="$t('labels.description')"
          class="mt-2"
        ></v-textarea>
        <AccessLevelSelector
          v-model="selectedOwnershipType"
          v-model:organization="selectedOrganization"
          :copyReport="copyReport"
          :reportAccess="reportAccess"
          :createdOrg="createdOrg"
          :consortiumOrgFilter="consortiumOrgFilter"
        ></AccessLevelSelector>
        <v-alert
          v-if="disabledSaveButtonComputed"
          type="warning"
          variant="outlined"
        >
          {{ $t("warnings.saved_with_tags") }}
        </v-alert>
      </v-card-text>
      <v-card-actions>
        <v-spacer></v-spacer>
        <v-btn @click="cancel()" variant="elevated" color="defaultButton">{{
          $t("cancel")
        }}</v-btn>
        <v-btn
          type="submit"
          color="primary"
          :disabled="!valid || loading || disabledSaveButtonComputed"
          :loading="loading"
          variant="elevated"
          >{{ submitButtonText }}
        </v-btn>
      </v-card-actions>
    </v-card>
  </v-form>
</template>

<script>
import AccessLevelSelector from "@/components/reporting/AccessLevelSelector";
import formRulesMixin from "@/mixins/formRulesMixin";
import { mapState } from "vuex";

export default {
  name: "ReportNamingWidget",

  mixins: [formRulesMixin],

  components: { AccessLevelSelector },

  props: {
    name: { type: String, required: false, default: "" },
    description: { type: String, required: false, default: "" },
    ownershipType: { type: String, required: false, default: "user" },
    loading: { type: Boolean, required: false },
    submitText: { type: String, required: false },
    title: { type: String, required: false },
    inputLabel: { type: String, required: false },
    copyReport: {
      type: Boolean,
      default: false,
    },
    consortiumOrgFilter: {
      type: Boolean,
      default: false,
    },
    reportAccess: { type: String, required: false },
    createdOrg: { type: Number, required: false },
    disabledSaveButton: { type: Boolean, required: false, default: false },
  },
  emits: ["update", "cancel", "update:ownershipType"],
  data() {
    return {
      newTitle: this.name,
      valid: false,
      newDescription: this.description,
      selectedOwnershipType: this.ownershipType || "user",
      selectedOrganization: this.createdOrg || null,
    };
  },

  computed: {
    ...mapState(["user"]),
    submitButtonText() {
      return this.submitText || this.$t("save");
    },
    titleTextComputed() {
      return this.title || this.$t("copy_report");
    },
    inputLabelComputed() {
      return this.inputLabel || this.$t("new_title");
    },
    disabledSaveButtonComputed() {
      return this.selectedOwnershipType === "sys" && this.disabledSaveButton;
    },
    // part of refactoring AccessLevelSelector instead of $refs, now it's in AccessLevelSelector.vue
    accessData() {
      let access = { owner: null, owner_organization: null };
      if (this.selectedOwnershipType === "user") {
        access.owner = this.user.pk;
      } else if (this.selectedOwnershipType === "org") {
        access.owner_organization = this.selectedOrganization;
      }
      return access;
    },
  },

  mounted() {
    this.$nextTick(() => {
      this.$refs.title.focus();
    });
  },

  methods: {
    cancel() {
      this.$emit("cancel");
    },
    update() {
      this.$emit("update", {
        title: this.newTitle,
        description: this.newDescription,
        access: this.accessData,
      });
    },
  },

  watch: {
    ownershipType(newValue) {
      this.selectedOwnershipType = newValue || "user";
    },
    createdOrg(newValue) {
      this.selectedOrganization = newValue;
    },
    selectedOwnershipType(newValue) {
      this.$emit("update:ownershipType", newValue);
    },
  },
};
</script>
