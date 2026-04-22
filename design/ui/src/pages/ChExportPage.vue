<i18n lang="yaml">
en:
  title: Data Hub Configuration
  search: Search exports...
  refresh: Refresh
  error_loading: Failed to load exports
  collapse: Collapse
  more_info: More information
  headers:
    organization: Organization
    status: Status
    last_sync: Last Sync
    ch_database: Database
    ch_username: User name
    ch_password: Password
    consortial_full_export: "Consortial full export"
  status:
    empty: Empty (no access logs found)
    running: Running
    completed: Completed
    failed: Failed
  no_exports_found: Data Hub is not configured for this organization. Please contact us at {email} to have it set up.
  no_exports_found_free: Data Hub is not configured for this organization. Please contact your CELUS administrator to have it set up.
  info_text: |
    Data Hub is an extra CELUS service designed for users who want to analyze CELUS data using external analytical tools.
  info_text_2: |
    The data is synchronized daily into a powerful dedicated analytical database {chLink} running on CELUS infrastructure.
    It is a suitable source for ingestion into Power BI, Tableau, Superset, Metabase and other analytical tools.
    It can be also queried directly using SQL.
  info_text_3: |
    You can learn more about this feature in our {link}.
  info_text_paid: |
    {note} Data Hub is a paid CELUS extension (see {link} for details). Please contact us at {email} for more information.
  info_text_free: |
    Please contact your CELUS administrator to request access to the Data Hub.
  info_link_text: documentation
  pricing_link_text: our pricing page
  note: "Note:"

cs:
  title: Nastavení Data Hub
  search: Hledat exporty...
  refresh: Obnovit
  error_loading: Nepodařilo se načíst exporty
  collapse: Sbalit
  more_info: Více informací
  headers:
    organization: Organizace
    status: Stav
    last_sync: Poslední synchronizace
    ch_database: Jméno databáze
    ch_username: Jméno uživatele
    ch_password: Heslo
    consortial_full_export: "Celkový export pro konzorcium"
  status:
    error: Prázdný (žádné záznamy nenalezeny)
    running: Běží
    completed: Dokončeno
    failed: Selhalo
  no_exports_found: Data Hub není pro tuto organizaci nastaven. Pokud jej chcete vyzkoušet, kontaktujte nás na {email}.
  no_exports_found_free: Data Hub není pro tuto organizaci nastaven. Kontaktujte svého CELUS administrátora, pokud chcete Data Hub aktivovat.
  info_text: |
    Data Hub je doplňková služba CELUS navržená pro uživatele, kteří chtějí analyzovat data uložená v systému CELUS pomocí externích analytických nástrojů.
  info_text_2: |
    Data jsou synchronizována denně do výkonné dedikované analytické databáze {chLink}, která běží na infrastruktuře CELUSu.
    Databázi lze propojit s nástroji jako Power BI, Tableau, Superset, Metabase a dalšími analytickými platformami.
    Databázi lze také dotazovat přímo pomocí SQL.
  info_text_3: |
    Více informací o této funkci naleznete v naší {link}.
  info_link_text: dokumentaci
  info_text_paid: |
    {note} Data Hub je placené rozšíření CELUSu. Kontaktujte nás na {email} pro více informací.
  info_text_free: |
    Kontaktujte svého CELUS administrátora, pokud chcete Data Hub aktivovat.
</i18n>

<template>
  <v-container fluid>
    <v-row>
      <v-col>
        <h2>{{ $t("title") }}</h2>

        <v-alert variant="tonal" class="mr-4 mt-4 mb-4">
          <p class="mb-2">{{ $t("info_text") }}</p>

          <i18n-t keypath="info_text_2" tag="p" class="mb-2">
            <template #chLink>
              <a
                href="https://clickhouse.com/"
                target="_blank"
                class="text-info active_link"
                >Clickhouse
                <v-icon size="x-small">fa fa-external-link-alt</v-icon>
              </a>
            </template>
          </i18n-t>
          <i18n-t keypath="info_text_3" tag="p" class="mb-2">
            <template #link>
              <a
                href="https://www.celus.net/help-center-cards/data-hub"
                target="_blank"
                rel="noopener noreferrer"
                class="text-info active_link"
              >
                {{ $t("info_link_text") }}
                <v-icon size="x-small">fa fa-external-link-alt</v-icon>
              </a>
            </template>
          </i18n-t>

          <i18n-t
            keypath="info_text_paid"
            v-if="paidDataHub && !exports.length"
            tag="p"
            class="mt-2"
          >
            <template #email>
              <a :href="`mailto:${contactEmail}`" class="text-info active_link">
                {{ contactEmail }}
              </a>
            </template>
            <template #link>
              <a
                href="https://celus.net/#pricing"
                target="_blank"
                class="text-info active_link"
              >
                {{ $t("pricing_link_text") }}
                <v-icon size="x-small">fa fa-external-link-alt</v-icon>
              </a>
            </template>
            <template #note>
              <v-icon size="x-small" color="info">fa fa-info-circle</v-icon>
            </template>
          </i18n-t>
        </v-alert>

        <v-card>
          <v-card-title>
            <v-btn @click="loadData" :loading="loading" color="primary">
              <v-icon start size="x-small">fa fa-refresh</v-icon>
              {{ $t("refresh") }}
            </v-btn>
          </v-card-title>

          <div v-if="!showManagementStuff">
            <ChExportDatabaseConnectionCard
              v-if="!loading && exports.length > 0"
              :export-obj="exports[0]"
              @export-finished="loadData"
              @export-started="loadData"
            />
            <div v-else-if="loading" class="text-center">
              <v-progress-circular indeterminate color="primary" />
            </div>
            <div v-else class="text-center">
              <v-alert type="info" variant="tonal" class="ma-4">
                <i18n-t
                  keypath="no_exports_found"
                  v-if="paidDataHub"
                  tag="p"
                  class="mb-2"
                >
                  <template #email>
                    <a
                      :href="`mailto:${contactEmail}`"
                      class="text-info active_link"
                    >
                      {{ contactEmail }}
                    </a>
                  </template>
                </i18n-t>
                <i18n-t
                  keypath="no_exports_found_free"
                  v-else
                  tag="p"
                  class="mb-2"
                >
                </i18n-t>
              </v-alert>
            </div>
          </div>
          <v-data-table
            v-else
            :headers="headers"
            :items="exports"
            :loading="loading"
            :search="search"
            item-value="id"
            show-expand
          >
            <template #item.organization="{ item }">
              <div class="d-flex align-center gap-2">
                <template v-if="item.organization">
                  {{ item.organization }}
                </template>
                <template v-else>
                  <span class="font-italic">{{
                    $t("headers.consortial_full_export")
                  }}</span>
                </template>
                <v-chip
                  v-if="item.integration"
                  size="x-small"
                  variant="flat"
                  color="secondary"
                  class="ml-2"
                >
                  {{ item.integration.name }}
                </v-chip>
              </div>
            </template>

            <template #item.status="{ item }">
              <v-chip
                :color="getStatusColor(item.status)"
                v-if="item.status"
                variant="flat"
                size="small"
              >
                {{ $t(`status.${item.status}`) }}
              </v-chip>
              <template v-else>-</template>
            </template>

            <template #item.last_sync="{ item }">
              {{ item.last_sync ? formatDateTime(item.last_sync) : "-" }}
            </template>

            <template
              #item.data-table-expand="{
                internalItem,
                isExpanded,
                toggleExpand,
              }"
            >
              <v-btn
                :append-icon="
                  isExpanded(internalItem)
                    ? 'fa fa-chevron-up'
                    : 'fa fa-chevron-down'
                "
                :text="
                  isExpanded(internalItem) ? $t('collapse') : $t('more_info')
                "
                class="text-none"
                color="medium-emphasis"
                size="small"
                variant="text"
                slim
                border
                @click="toggleExpand(internalItem)"
              ></v-btn>
            </template>

            <template #expanded-row="{ item }">
              <tr>
                <td :colspan="headers.length">
                  <ChExportDatabaseConnectionCard
                    :export-obj="item"
                    @export-finished="loadData"
                    @export-started="loadData"
                  />
                </td>
              </tr>
            </template>
          </v-data-table>
        </v-card>
      </v-col>
    </v-row>
  </v-container>
</template>

<script>
import ChExportDatabaseConnectionCard from "@/components/ch-export/ChExportDatabaseConnectionCard.vue";
import cancellation from "@/mixins/cancellation";
import { format } from "date-fns";
import { mapActions, mapGetters, mapState } from "vuex";

export default {
  name: "ExportTasksPage",
  components: {
    ChExportDatabaseConnectionCard,
  },
  mixins: [cancellation],

  data() {
    return {
      exports: [],
      loading: false,
      search: "",
      headers: [
        {
          title: this.$t("headers.organization"),
          key: "organization",
          sortable: true,
        },
        { title: this.$t("headers.status"), key: "status", sortable: true },
        {
          title: this.$t("headers.last_sync"),
          key: "last_sync",
          sortable: true,
        },
        {
          title: this.$t("headers.ch_database"),
          key: "ch_database",
          sortable: false,
        },
      ],
    };
  },

  computed: {
    ...mapGetters({
      showManagementStuff: "showManagementStuff",
      contactEmail: "contactEmail",
      paidDataHub: "paidDataHub",
    }),
    ...mapState({
      organizationId: "selectedOrganizationId",
    }),
    url() {
      // when normal user is viewing one organization, we only want to show the
      // export for that organization;
      // for managers, we want to show all exports - regardless of organization;
      if (this.showManagementStuff) {
        return "/api/ch-export/exports/";
      }
      if (this.organizationId) {
        return `/api/ch-export/exports/?organization=${this.organizationId}`;
      }
      return null;
    },
  },

  methods: {
    ...mapActions({
      showSnackbar: "showSnackbar",
    }),
    async loadData() {
      if (!this.url) {
        this.exports = [];
        return;
      }
      this.loading = true;
      const { response, error } = await this.http({
        url: this.url,
        dontShowError: true,
      });
      if (error) {
        this.showSnackbar({
          content: this.$t("error_loading"),
          color: "error",
        });
      } else if (response) {
        this.exports = response.data;
      }
      this.loading = false;
    },

    getStatusColor(status) {
      const colors = {
        empty: "grey",
        running: "blue",
        completed: "green",
        failed: "red",
      };
      return colors[status] || "grey";
    },

    formatDateTime(dateString) {
      if (!dateString) return "-";
      return format(new Date(dateString), "yyyy-MM-dd HH:mm:ss");
    },
  },

  watch: {
    url: {
      immediate: true,
      handler() {
        if (this.url) {
          this.loadData();
        }
      },
    },
  },
};
</script>
