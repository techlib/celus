<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<i18n lang="yaml" src="@/locales/dialog.yaml"></i18n>

<i18n lang="yaml" src="@/locales/reporting.yaml"></i18n>

<template>
  <div>
    <v-select
      v-model="ownershipType"
      :items="ownershipTypes"
      :label="$t('title_fields.access_level')"
      :rules="[rules.required]"
      :disabled="disabled"
      :hide-details="isSystemWithOrgFilter"
    >
      <template #item="{ item, props }">
        <v-list-item v-bind="props">
          <template #prepend>
            <v-icon color="#999999" class="mr-1 fa-fw" size="small"
              >fa {{ item.raw.icon }}
            </v-icon>
          </template>
          <v-list-item-subtitle v-if="!short">
            {{ $t("access_level_tt." + item.raw.value) }}
          </v-list-item-subtitle>
        </v-list-item>
      </template>
      <template #selection="{ item, props }">
        <v-icon v-bind="props" color="#999999" class="mr-1 fa-fw" size="small"
          >fa {{ item.raw.icon }}
        </v-icon>
        {{ item.raw.title }}
      </template>
    </v-select>
    <div
      v-if="isSystemWithOrgFilter"
      class="text-warning text-caption d-flex align-center"
    >
      <v-icon color="warning" class="mr-4 fa-fw" size="x-small"
        >fa fa-exclamation-triangle</v-icon
      >
      <span>{{ $t("warnings.saved_with_organization_filter") }}</span>
    </div>
    <v-select
      v-model="selectedOrganization"
      :items="availableOrganizations"
      :label="$t('organization')"
      v-if="ownershipType === 'org'"
      :rules="[rules.required]"
      :disabled="disabled"
    ></v-select>
  </div>
</template>

<script>
import { FlexiReport } from "@/libs/flexi-reports";
import formRulesMixin from "@/mixins/formRulesMixin";
import { mapGetters, mapState } from "vuex";

export default {
  name: "AccessLevelSelector",

  mixins: [formRulesMixin],

  emits: ["update:modelValue", "update:organization", "update:isValidOrg"],

  props: {
    createdOrg: { type: Number, required: false },
    modelValue: { type: String, required: false, default: "user" },
    organization: { type: Number, required: false, default: null },
    short: { default: false, type: Boolean },
    disabled: { default: false, type: Boolean },
    copyReport: {
      type: Boolean,
      default: false,
    },
    reportAccess: { type: String, required: false },
    createNew: { type: Boolean, default: false },
    consortiumOrgFilter: { type: Boolean, default: false },
  },

  data() {
    return {
      ownershipType: this.modelValue || "user",
      selectedOrganization: this.organization || this.createdOrg,
    };
  },

  computed: {
    ...mapState(["user"]),
    ...mapGetters(["organizationItems"]),
    canCreateOrganizationReport() {
      if (this.user.is_superuser || this.user.is_admin_of_master_organization) {
        return true;
      }
      if (this.organizationItems.find((item) => item.is_admin)) {
        return true;
      }
      return false;
    },
    isSystemWithOrgFilter() {
      return this.consortiumOrgFilter && this.ownershipType === "sys";
    },
    canCreateConsortialReport() {
      return (
        this.user.is_superuser || this.user.is_admin_of_master_organization
      );
    },
    ownershipTypes() {
      let ret = [
        {
          value: "user",
          title: this.$t("access_level.user"),
          icon: FlexiReport.accessLeveLToIcon["user"],
        },
      ];
      if (this.canCreateOrganizationReport) {
        ret.push({
          value: "org",
          title: this.$t("access_level.org"),
          icon: FlexiReport.accessLeveLToIcon["org"],
        });
      }
      if (this.canCreateConsortialReport) {
        ret.push({
          value: "sys",
          title: this.$t("access_level.sys"),
          icon: FlexiReport.accessLeveLToIcon["sys"],
        });
      }
      if (
        this.disabled &&
        !ret.some((item) => item.value === this.ownershipType)
      ) {
        ret.push({
          value: this.ownershipType,
          title: this.$t(`access_level.${this.ownershipType}`),
          icon: FlexiReport.accessLeveLToIcon[this.ownershipType],
        });
      }
      return ret;
    },
    availableOrganizations() {
      if (!this.disabled) {
        return this.organizationItems
          .filter(
            (item) =>
              item.is_admin ||
              ((this.user.is_superuser ||
                this.user.is_user_of_master_organization) &&
                item.pk !== -1),
          )
          .map((item) => ({ value: item.pk, title: item.name }));
      } else {
        return this.organizationItems.map((item) => ({
          value: item.pk,
          title: item.name,
        }));
      }
    },
    isValidOrg() {
      if (this.ownershipType === "org") {
        return !!this.selectedOrganization;
      }
      return true;
    },
  },

  methods: {
    // Use separate emitters so the parent gets an up-to-date isValidOrg
    // when either ownershipType or selectedOrganization changes.
    emitState() {
      this.$emit("update:modelValue", this.ownershipType);
      this.$emit("update:isValidOrg", this.isValidOrg);
    },
    emitOrganization() {
      this.$emit("update:organization", this.selectedOrganization);
      this.$emit("update:isValidOrg", this.isValidOrg);
    },
    // when switching to org access, keep a valid organization selected
    ensureSelectedOrganization() {
      if (
        this.copyReport &&
        this.availableOrganizations.some(
          (org) => org.value === this.selectedOrganization,
        )
      ) {
        return;
      }

      const firstAdminOrg = this.organizationItems.find(
        (item) => item.is_admin,
      );
      if (firstAdminOrg) {
        this.selectedOrganization = firstAdminOrg.pk;
      } else if (
        this.createdOrg &&
        this.availableOrganizations.some((org) => org.value === this.createdOrg)
      ) {
        this.selectedOrganization = this.createdOrg;
      } else {
        this.selectedOrganization = null;
      }
    },
    defaultOwnerShip() {
      const consortUser =
        this.user.is_superuser ||
        this.user.is_admin_of_master_organization ||
        this.user.is_user_of_master_organization;
      if (this.copyReport) {
        if (
          this.ownershipTypes.some((item) => item.value === this.reportAccess)
        ) {
          return (this.ownershipType = this.reportAccess);
        }
        this.ownershipType = this.ownershipTypes.at(-1).value;
      }

      if (!this.copyReport) {
        if (
          this.createNew &&
          this.ownershipTypes.some((item) => item.value === this.ownershipType)
        ) {
          return;
        }
        if (consortUser && this.consortiumOrgFilter) {
          this.ownershipType = this.ownershipTypes[0].value;
        } else {
          this.ownershipType = this.ownershipTypes.at(-1).value;
        }
      }
    },
  },

  created() {
    this.defaultOwnerShip();
    this.emitState();
  },

  watch: {
    modelValue(newValue) {
      this.ownershipType = newValue || "user";
    },
    organization(newValue) {
      this.selectedOrganization = newValue;
    },
    ownershipType(newValue) {
      if (newValue === "org") {
        this.ensureSelectedOrganization();
      }
      this.emitState();
    },
    selectedOrganization() {
      this.emitOrganization();
    },
  },
};
</script>
