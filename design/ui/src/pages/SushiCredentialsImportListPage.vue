<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<i18n lang="yaml" src="@/locales/sushi_import.yaml"></i18n>

<template>
  <v-container fluid>
    <!-- Page header -->
    <v-row align="center" class="mb-2">
      <v-col>
        <h2>{{ $t("title") }}</h2>
      </v-col>
      <v-col cols="auto">
        <v-tooltip location="bottom">
          <template #activator="{ props }">
            <v-btn
              color="primary"
              v-bind="props"
              @click="showUploadDialog = true"
            >
              <v-icon size="small" class="mr-2">fa fa-upload</v-icon>
              {{ $t("upload") }}
            </v-btn>
          </template>
          {{ $t("upload_tooltip") }}
        </v-tooltip>
      </v-col>
    </v-row>

    <!-- Import files table -->
    <v-row>
      <v-col>
        <v-card>
          <v-data-table
            :items="importFiles"
            :headers="headers"
            :loading="loading"
            :no-data-text="$t('no_imports')"
            item-value="pk"
            @click:row="navigateToDetail"
            hover
          >
            <!-- State chip -->
            <template #item.state="{ item }">
              <v-chip :color="stateColor(item.state)" size="small" label>
                {{ $t(`state.${item.state}`) }}
              </v-chip>
            </template>

            <!-- Name -->
            <template #item.name="{ item }">
              <span v-if="item.name">{{ item.name }}</span>
              <span v-else class="text-disabled">{{
                $t("name_placeholder")
              }}</span>
            </template>

            <!-- Organization -->
            <template #item.organization="{ item }">
              {{ orgName(item.organization) }}
            </template>

            <!-- Update behavior -->
            <template #item.update_behavior="{ item }">
              {{ $t(`update_behavior.${item.update_behavior}`) }}
            </template>

            <!-- Created date -->
            <template #item.created="{ item }">
              {{ isoDateTimeFormat(item.created) }}
            </template>

            <!-- Preflight stats summary -->
            <template #item.preflight_stats="{ item }">
              <span class="text-caption">{{
                statsSummary(item.preflight_stats)
              }}</span>
            </template>

            <!-- Import stats summary -->
            <template #item.import_stats="{ item }">
              <span class="text-caption">{{
                statsSummary(item.import_stats)
              }}</span>
            </template>

            <!-- Actions -->
            <template #item.actions="{ item }">
              <div class="d-flex ga-1" @click.stop>
                <v-tooltip v-if="item.annotated_file_preflight" location="top">
                  <template #activator="{ props }">
                    <v-btn
                      icon
                      size="small"
                      variant="text"
                      v-bind="props"
                      :href="item.annotated_file_preflight"
                    >
                      <v-icon size="small">fa fa-file-excel</v-icon>
                    </v-btn>
                  </template>
                  {{ $t("download_preflight") }}
                </v-tooltip>

                <v-tooltip v-if="item.state === 'imported'" location="top">
                  <template #activator="{ props }">
                    <v-btn
                      icon
                      size="small"
                      variant="text"
                      v-bind="props"
                      :href="`/api/sushi-credentials-import-file/${item.pk}/annotated-file-import/`"
                    >
                      <v-icon size="small" color="success"
                        >fa fa-file-excel</v-icon
                      >
                    </v-btn>
                  </template>
                  {{ $t("download_import") }}
                </v-tooltip>

                <v-tooltip location="top">
                  <template #activator="{ props }">
                    <v-btn
                      icon
                      size="small"
                      variant="text"
                      v-bind="props"
                      @click="navigateToDetail(null, { item })"
                    >
                      <v-icon size="small">fa fa-arrow-right</v-icon>
                    </v-btn>
                  </template>
                  {{ $t("view_detail") }}
                </v-tooltip>
              </div>
            </template>
          </v-data-table>
        </v-card>
      </v-col>
    </v-row>

    <!-- Upload dialog -->
    <v-dialog
      v-model="showUploadDialog"
      max-width="560px"
      @click:outside="uploadError = null"
    >
      <v-card>
        <v-card-title>{{ $t("upload") }}</v-card-title>
        <v-card-text>
          <v-alert
            v-if="uploadError"
            type="error"
            variant="tonal"
            class="mb-3"
            closable
            @click:close="uploadError = null"
          >
            {{ uploadError }}
          </v-alert>

          <v-file-input
            v-model="uploadFile"
            accept=".xlsx"
            :label="$t('title_fields.data_file')"
            prepend-icon="fa fa-file-excel"
            show-size
            clearable
          ></v-file-input>

          <!-- Organization selector -->
          <v-autocomplete
            v-model="uploadOrgId"
            :items="organizationChoices"
            item-title="name"
            item-value="pk"
            :label="$t('col.organization')"
            clearable
            clear-icon="fas fa-times"
            :placeholder="$t('whole_consortium')"
            :hint="uploadOrgId ? '' : $t('whole_consortium')"
            persistent-hint
          ></v-autocomplete>

          <v-select
            v-model="uploadUpdateBehavior"
            :items="updateBehaviorItems"
            :label="$t('col.update_behavior')"
            class="mt-2"
          ></v-select>

          <v-text-field
            v-model="uploadName"
            :label="$t('name_label')"
            class="mt-2"
            clearable
          ></v-text-field>

          <v-textarea
            v-model="uploadDescription"
            :label="$t('description_label')"
            class="mt-2"
            rows="2"
            variant="underlined"
            auto-grow
          ></v-textarea>
        </v-card-text>
        <v-card-actions>
          <v-spacer></v-spacer>
          <v-btn
            variant="text"
            @click="
              showUploadDialog = false;
              uploadError = null;
            "
          >
            {{ $t("actions.cancel") }}
          </v-btn>
          <v-btn
            color="primary"
            :disabled="!uploadFile"
            :loading="uploading"
            @click="uploadImportFile"
          >
            {{ $t("actions.upload_data") }}
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </v-container>
</template>

<script>
import { isoDateTimeFormat } from "@/libs/dates";
import { stateColor } from "@/libs/sushi-import";
import axios from "axios";
import { mapActions, mapGetters, mapState } from "vuex";

export default {
  name: "SushiCredentialsImportListPage",

  data() {
    return {
      importFiles: [],
      loading: false,
      showUploadDialog: false,
      uploading: false,
      uploadFile: null,
      uploadOrgId: null,
      uploadUpdateBehavior: "update_none",
      uploadName: "",
      uploadDescription: "",
      uploadError: null,
    };
  },

  computed: {
    ...mapState({
      organizations: "organizations",
      selectedOrganizationId: "selectedOrganizationId",
    }),
    ...mapGetters({
      organizationItems: "organizationItems",
    }),

    /** Org choices for the upload dialog: real orgs only (pk > 0), no "-1 all" entry. */
    organizationChoices() {
      if (!this.organizationItems) return [];
      return this.organizationItems.filter((o) => o.pk > 0);
    },

    headers() {
      return [
        { title: this.$t("col.created"), key: "created", width: "180px" },
        { title: this.$t("col.state"), key: "state", width: "160px" },
        { title: this.$t("col.name"), key: "name" },
        { title: this.$t("col.organization"), key: "organization" },
        { title: this.$t("col.update_behavior"), key: "update_behavior" },
        {
          title: this.$t("col.preflight_stats"),
          key: "preflight_stats",
          sortable: false,
        },
        {
          title: this.$t("col.import_stats"),
          key: "import_stats",
          sortable: false,
        },
        {
          title: this.$t("col.actions"),
          key: "actions",
          sortable: false,
          align: "end",
        },
      ];
    },

    updateBehaviorItems() {
      return ["update_none", "update_not_verified", "update_all"].map((v) => ({
        value: v,
        title: this.$t(`update_behavior.${v}`),
      }));
    },
  },

  methods: {
    ...mapActions(["showSnackbar"]),
    isoDateTimeFormat,
    stateColor,

    orgName(id) {
      if (!id) return this.$t("whole_consortium");
      return this.organizations?.[id]?.name || String(id);
    },

    statsSummary(stats) {
      if (!stats || Object.keys(stats).length === 0) return "—";
      const parts = [];
      if (stats.added) parts.push(this.$t("stats.added", { n: stats.added }));
      if (stats.diff_updated)
        parts.push(this.$t("stats.diff_updated", { n: stats.diff_updated }));
      const skipped =
        (stats.skipped || 0) +
        (stats.empty_customer_id || 0) +
        (stats.duplicates_skipped || 0);
      if (skipped) parts.push(this.$t("stats.skipped", { n: skipped }));
      if (stats.error) parts.push(this.$t("stats.error", { n: stats.error }));
      return parts.join(" · ") || "—";
    },

    navigateToDetail(_event, { item }) {
      this.$router.push({
        name: "sushi-credentials-import-detail",
        params: { id: item.pk },
      });
    },

    async loadImportFiles() {
      this.loading = true;
      try {
        const resp = await axios.get("/api/sushi-credentials-import-file/");
        this.importFiles = resp.data.results ?? resp.data;
      } catch (e) {
        this.showSnackbar({ content: String(e), color: "error" });
      } finally {
        this.loading = false;
      }
    },

    async uploadImportFile() {
      if (!this.uploadFile) return;
      this.uploadError = null;
      this.uploading = true;
      try {
        const fd = new FormData();
        fd.append("data_file", this.uploadFile);
        fd.append("update_behavior", this.uploadUpdateBehavior);
        if (this.uploadOrgId) {
          fd.append("organization", this.uploadOrgId);
        }
        if (this.uploadName) {
          fd.append("name", this.uploadName);
        }
        if (this.uploadDescription) {
          fd.append("description", this.uploadDescription);
        }
        const resp = await axios.post(
          "/api/sushi-credentials-import-file/",
          fd,
        );
        const importFileId = resp.data.pk;

        // Trigger preflight immediately after upload
        await axios.post(
          `/api/sushi-credentials-import-file/${importFileId}/preflight/`,
        );

        this.showUploadDialog = false;
        this.uploadFile = null;
        this.uploadUpdateBehavior = "update_none";
        this.uploadName = "";
        this.uploadDescription = "";
        this.uploadOrgId =
          this.selectedOrganizationId > 0 ? this.selectedOrganizationId : null;

        // Navigate to detail page where polling will pick up the preflight result
        this.$router.push({
          name: "sushi-credentials-import-detail",
          params: { id: importFileId },
        });
      } catch (e) {
        this.uploadError = this.apiErrorMessage(e);
      } finally {
        this.uploading = false;
      }
    },

    /** Extract a user-facing message from an API error (e.g. 400 validation). */
    apiErrorMessage(e) {
      const data = e?.response?.data;
      if (!data) return String(e);
      if (typeof data === "string") return data;
      const list = Array.isArray(data) ? data : Object.values(data).flat();
      return list.map((m) => m.toString()).join("\n");
    },
  },

  mounted() {
    // Default upload org to current selection (skip -1 "all orgs" virtual entry)
    this.uploadOrgId =
      this.selectedOrganizationId > 0 ? this.selectedOrganizationId : null;
    this.loadImportFiles();
  },
};
</script>
