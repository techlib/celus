<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<i18n lang="yaml" src="@/locales/sushi_import.yaml"></i18n>

<template>
  <v-container fluid>
    <!-- Back navigation -->
    <v-row class="mb-1">
      <v-col>
        <v-btn
          variant="text"
          size="small"
          :to="{ name: 'sushi-credentials-import-list' }"
          prepend-icon="fa fa-arrow-left"
        >
          {{ $t("back") }}
        </v-btn>
      </v-col>
    </v-row>

    <template v-if="importFile">
      <!-- Info card -->
      <v-row>
        <v-col cols="12">
          <v-card>
            <v-card-title class="d-flex align-center ga-3">
              {{ $t("import_file", { id: importFile.pk }) }}
              <span v-if="importFile.name" class="text-h6 font-weight-regular">
                – {{ importFile.name }}
              </span>
              <v-chip :color="stateColor(importFile.state)" size="small" label>
                {{ $t(`state.${importFile.state}`) }}
              </v-chip>
              <v-progress-circular
                v-if="isProcessing"
                indeterminate
                size="20"
                width="2"
                color="warning"
              ></v-progress-circular>
            </v-card-title>

            <v-card-text>
              <!-- Description (only shown if set) -->
              <p v-if="importFile.description" class="text-body-2 mb-3">
                {{ importFile.description }}
              </p>

              <v-row dense>
                <!-- Basic metadata -->
                <v-col cols="12" sm="6" md="3">
                  <div class="text-caption text-medium-emphasis">
                    {{ $t("col.created") }}
                  </div>
                  <div>{{ isoDateTimeFormat(importFile.created) }}</div>
                </v-col>
                <v-col cols="12" sm="6" md="3">
                  <div class="text-caption text-medium-emphasis">
                    {{ $t("col.update_behavior") }}
                  </div>
                  <div>
                    {{ $t(`update_behavior.${importFile.update_behavior}`) }}
                  </div>
                </v-col>
                <v-col cols="12" sm="6" md="3">
                  <div class="text-caption text-medium-emphasis">
                    {{ $t("col.file_size") }}
                  </div>
                  <div>{{ filesize(importFile.file_size) }}</div>
                </v-col>
                <v-col cols="12" sm="6" md="3">
                  <div class="text-caption text-medium-emphasis">
                    {{ $t("col.organization") }}
                  </div>
                  <div>{{ orgName }}</div>
                </v-col>
              </v-row>

              <!-- Stats -->
              <v-row v-if="hasStats" class="mt-2" dense>
                <v-col v-if="hasPreflightStats" cols="12" md="6">
                  <div class="text-subtitle-2 mb-1">
                    {{ $t("stats.preflight") }}
                  </div>
                  <StatChips :stats="importFile.preflight_stats" />
                </v-col>
                <v-col v-if="hasImportStats" cols="12" md="6">
                  <div class="text-subtitle-2 mb-1">
                    {{ $t("stats.import") }}
                  </div>
                  <StatChips :stats="importFile.import_stats" />
                </v-col>
              </v-row>
            </v-card-text>

            <!-- Action buttons -->
            <v-card-actions class="flex-wrap ga-2 px-4 pb-4">
              <!-- Run preflight -->
              <v-tooltip location="top" v-if="canPreflight">
                <template #activator="{ props }">
                  <v-btn
                    v-bind="props"
                    color="primary"
                    :loading="actionLoading === 'preflight'"
                    @click="runPreflight"
                  >
                    <v-icon size="small" class="mr-2">fa fa-search</v-icon>
                    {{ $t("run_preflight") }}
                  </v-btn>
                </template>
                {{ $t("run_preflight_tooltip") }}
              </v-tooltip>

              <!-- Run import -->
              <v-tooltip location="top" v-if="canImport">
                <template #activator="{ props }">
                  <v-btn
                    v-bind="props"
                    color="success"
                    variant="elevated"
                    :loading="actionLoading === 'import'"
                    @click="runImport"
                  >
                    <v-icon size="small" class="mr-2"
                      >fas fa-file-import</v-icon
                    >
                    {{ $t("run_import") }}
                  </v-btn>
                </template>
                {{ $t("run_import_tooltip") }}
              </v-tooltip>

              <!-- Download preflight annotated file -->
              <v-tooltip
                v-if="
                  importFile.annotated_file_preflight &&
                  importFile.state === 'preflight'
                "
                location="top"
              >
                <template #activator="{ props }">
                  <v-btn
                    v-bind="props"
                    color="info"
                    :href="importFile.annotated_file_preflight"
                  >
                    <v-icon size="small" class="mr-2">fa fa-file-excel</v-icon>
                    {{ $t("download_preflight") }}
                  </v-btn>
                </template>
                {{ $t("download_preflight_tooltip") }}
              </v-tooltip>

              <!-- Download (and regenerate) import annotated file -->
              <v-tooltip v-if="importFile.state === 'imported'" location="top">
                <template #activator="{ props }">
                  <v-btn
                    v-bind="props"
                    color="success"
                    :href="`/api/sushi-credentials-import-file/${importFile.pk}/annotated-file-import/`"
                  >
                    <v-icon size="small" class="mr-2">fa fa-download</v-icon>
                    {{ $t("download_import") }}
                  </v-btn>
                </template>
                {{ $t("download_import_tooltip") }}
              </v-tooltip>

              <v-spacer></v-spacer>

              <!-- Delete -->
              <v-tooltip location="top">
                <template #activator="{ props }">
                  <v-btn
                    v-bind="props"
                    color="error"
                    :loading="actionLoading === 'delete'"
                    @click="openDeleteDialog"
                  >
                    <v-icon size="small" class="mr-2">fa fa-trash</v-icon>
                    {{ $t("delete") }}
                  </v-btn>
                </template>
                {{ $t("delete_tooltip") }}
              </v-tooltip>
            </v-card-actions>
          </v-card>
        </v-col>
      </v-row>

      <!-- Processing notice -->
      <v-row v-if="isProcessing">
        <v-col>
          <v-alert type="info" variant="tonal">
            {{ $t("processing") }}
          </v-alert>
        </v-col>
      </v-row>

      <!-- Credentials list -->
      <template v-if="importFile.state === 'imported'">
        <v-row class="mt-2">
          <v-col cols="auto" class="ms-1">
            <v-btn-toggle
              v-model="credentialOriginFilter"
              mandatory
              variant="outlined"
              density="compact"
              color="primary"
              divided
            >
              <v-btn value="all">{{ $t("origin_filter.all") }}</v-btn>
              <v-btn value="created">{{ $t("origin_filter.created") }}</v-btn>
              <v-btn value="existing">{{ $t("origin_filter.existing") }}</v-btn>
            </v-btn-toggle>
          </v-col>
        </v-row>
        <v-row class="mt-0 pt-0">
          <v-col class="px-0 pt-0">
            <SushiCredentialsManagementWidget
              :import-file-id="importFile.pk"
              :organization-id="null"
              :import-file-origin="
                credentialOriginFilter === 'all' ? null : credentialOriginFilter
              "
              no-legend
            />
          </v-col>
        </v-row>
      </template>
    </template>

    <!-- Loading skeleton -->
    <v-row v-else-if="loading">
      <v-col>
        <v-skeleton-loader type="card"></v-skeleton-loader>
      </v-col>
    </v-row>

    <!-- Delete dialog -->
    <v-dialog v-model="showDeleteDialog" max-width="480px">
      <v-card>
        <v-card-title>
          {{ $t("delete_dialog_title", { id: importFileId }) }}
        </v-card-title>
        <v-card-text v-if="importFile.state === 'imported'">
          <p class="mb-3">{{ $t("delete_dialog_intro") }}</p>
          <v-radio-group v-model="deleteCredentialsMode" hide-details>
            <v-radio
              value="none"
              :label="$t('delete_credentials.none')"
            ></v-radio>
            <v-radio
              value="created"
              :label="$t('delete_credentials.created')"
            ></v-radio>
            <!-- The following is dangerous, so it is turned off by default -->
            <v-radio
              v-if="allowDeleteAllMatchedCredentials"
              value="all"
              :label="$t('delete_credentials.all')"
            ></v-radio>
          </v-radio-group>
        </v-card-text>
        <v-card-actions>
          <v-spacer></v-spacer>
          <v-btn variant="text" @click="showDeleteDialog = false">
            {{ $t("actions.cancel") }}
          </v-btn>
          <v-btn
            color="error"
            :loading="actionLoading === 'delete'"
            @click="confirmDelete"
          >
            <v-icon size="small" class="mr-2">fa fa-trash</v-icon>
            {{ $t("delete") }}
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </v-container>
</template>

<script>
import StatChips from "@/components/sushi/StatChips.vue";
import SushiCredentialsManagementWidget from "@/components/sushi/SushiCredentialsManagementWidget.vue";
import { isoDateTimeFormat } from "@/libs/dates";
import { stateColor } from "@/libs/sushi-import";
import axios from "axios";
import { filesize } from "filesize";
import { mapActions, mapState } from "vuex";

const POLLING_INTERVAL_MS = 3000;
const POLLING_STATES = ["preprocessing", "importing"];

export default {
  name: "SushiCredentialsImportDetailPage",

  components: {
    SushiCredentialsManagementWidget,
    StatChips,
  },

  props: {
    allowDeleteAllMatchedCredentials: {
      type: Boolean,
      default: false, // set to true to allow deleting all matched credentials
    },
  },

  data() {
    return {
      importFile: null,
      loading: false,
      actionLoading: null,
      pollTimer: null,
      showDeleteDialog: false,
      deleteCredentialsMode: "none",
      credentialOriginFilter: "all",
    };
  },

  computed: {
    ...mapState({
      organizations: "organizations",
    }),

    importFileId() {
      return Number(this.$route.params.id);
    },

    orgName() {
      const id = this.importFile?.organization;
      if (!id) return this.$t("whole_consortium");
      return this.organizations?.[id]?.name || String(id);
    },
    isProcessing() {
      return this.importFile && POLLING_STATES.includes(this.importFile.state);
    },
    canPreflight() {
      return (
        this.importFile &&
        ["new", "preflight_failed"].includes(this.importFile.state)
      );
    },
    canImport() {
      return this.importFile && this.importFile.state === "preflight";
    },
    hasPreflightStats() {
      return (
        this.importFile &&
        this.importFile.preflight_stats &&
        Object.keys(this.importFile.preflight_stats).length > 0
      );
    },
    hasImportStats() {
      return (
        this.importFile &&
        this.importFile.import_stats &&
        Object.keys(this.importFile.import_stats).length > 0
      );
    },
    hasStats() {
      return this.hasPreflightStats || this.hasImportStats;
    },
  },

  methods: {
    ...mapActions(["showSnackbar"]),
    isoDateTimeFormat,
    filesize,
    stateColor,

    async loadImportFile() {
      this.loading = !this.importFile;
      try {
        const resp = await axios.get(
          `/api/sushi-credentials-import-file/${this.importFileId}/`,
        );
        this.importFile = resp.data;
        this.managePollTimer();
      } catch (e) {
        this.showSnackbar({ content: String(e), color: "error" });
      } finally {
        this.loading = false;
      }
    },

    managePollTimer() {
      if (this.isProcessing && !this.pollTimer) {
        this.pollTimer = setInterval(
          () => this.loadImportFile(),
          POLLING_INTERVAL_MS,
        );
      } else if (!this.isProcessing && this.pollTimer) {
        clearInterval(this.pollTimer);
        this.pollTimer = null;
      }
    },

    async runPreflight() {
      this.actionLoading = "preflight";
      try {
        await axios.post(
          `/api/sushi-credentials-import-file/${this.importFileId}/preflight/`,
        );
        await this.loadImportFile();
      } catch (e) {
        this.showSnackbar({
          content: this.$t("action_error", { msg: e }),
          color: "error",
        });
      } finally {
        this.actionLoading = null;
      }
    },

    async runImport() {
      this.actionLoading = "import";
      try {
        await axios.post(
          `/api/sushi-credentials-import-file/${this.importFileId}/import/`,
        );
        await this.loadImportFile();
      } catch (e) {
        this.showSnackbar({
          content: this.$t("action_error", { msg: e }),
          color: "error",
        });
      } finally {
        this.actionLoading = null;
      }
    },

    openDeleteDialog() {
      this.deleteCredentialsMode = "none";
      this.showDeleteDialog = true;
    },

    async confirmDelete() {
      this.actionLoading = "delete";
      try {
        await axios.delete(
          `/api/sushi-credentials-import-file/${this.importFileId}/`,
          { params: { delete_credentials: this.deleteCredentialsMode } },
        );
        this.showDeleteDialog = false;
        this.showSnackbar({
          content: this.$t("delete_success"),
          color: "success",
        });
        this.$router.push({ name: "sushi-credentials-import-list" });
      } catch (e) {
        this.showSnackbar({
          content: this.$t("action_error", { msg: e }),
          color: "error",
        });
      } finally {
        this.actionLoading = null;
      }
    },
  },

  mounted() {
    this.loadImportFile();
  },

  beforeUnmount() {
    if (this.pollTimer) {
      clearInterval(this.pollTimer);
    }
  },
};
</script>
