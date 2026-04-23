<template>
  <v-card>
    <v-card-text>
      <v-row>
        <v-col cols="12">
          <v-btn-toggle
            v-model="viewType"
            class="float-sm-right"
            density="compact"
            variant="outlined"
            divided
          >
            <v-btn value="interest" size="small">
              <v-icon size="small" icon="fa fa-list"></v-icon>
            </v-btn>
            <v-btn value="chart" size="small">
              <v-icon size="small" icon="fas fa-chart-bar"></v-icon>
            </v-btn>
            <v-btn value="cost" size="small">
              <v-icon size="small" icon="fa fa-dollar-sign"></v-icon>
            </v-btn>
          </v-btn-toggle>
        </v-col>
      </v-row>
      <div v-if="viewType === 'chart'" class="pt-10" style="min-height: 70vh">
        <PlatformInterestChart :platforms="platforms">
          <v-btn :href="platformInterestURL + '&format=csv'" color="secondary">
            <v-icon left size="small" class="mr-2">fas fa-file-export</v-icon>
            Export
          </v-btn>
        </PlatformInterestChart>
      </div>
      <div v-else-if="viewType === 'cost'">
        <PlatformCostList
          :loading="loading"
          :platforms="platforms"
        ></PlatformCostList>
      </div>
      <div v-else>
        <PlatformList
          :loading="loading"
          :platforms="platforms"
          @update-platforms="loadPlatforms"
        ></PlatformList>
      </div>
    </v-card-text>
  </v-card>
</template>

<script>
import PlatformCostList from "@/components/PlatformCostList";
import PlatformInterestChart from "@/components/PlatformInterestChart";
import PlatformList from "@/components/PlatformList";
import {
  createEmptyInterestRecord,
  createLoadingInterestRecord,
} from "@/libs/interest";
import { formatInteger } from "@/libs/numbers";
import cancellation from "@/mixins/cancellation";
import { mapActions, mapGetters, mapState } from "vuex";

export default {
  name: "PlatformOverviewWidget",

  mixins: [cancellation],

  components: {
    PlatformCostList,
    PlatformInterestChart,
    PlatformList,
  },

  props: {},
  emits: ["loaded", "view-type"],

  data() {
    return {
      platforms: [],
      loading: false,
      viewType: "interest",
      annotations: {},
    };
  },
  computed: {
    ...mapState({
      selectedOrganizationId: "selectedOrganizationId",
    }),
    ...mapGetters({
      formatNumber: "formatNumber",
      dateRangeStart: "dateRangeStartText",
      dateRangeEnd: "dateRangeEndText",
      showAdminStuff: "showAdminStuff",
      organizationSelected: "organizationSelected",
      allowUserCreatePlatforms: "allowUserCreatePlatforms",
    }),
    ...mapGetters("interest", {
      activeInterestGroups: "selectedGroupObjects",
    }),
    platformsURL() {
      return `/api/organization/${this.selectedOrganizationId}/platform/?start=${this.dateRangeStart}&end=${this.dateRangeEnd}&used_only`;
    },
    platformInterestURL() {
      return `/api/organization/${this.selectedOrganizationId}/platform-interest/?start=${this.dateRangeStart}&end=${this.dateRangeEnd}`;
    },
    platformTitleCountURL() {
      return `/api/organization/${this.selectedOrganizationId}/platform/title-count/?start=${this.dateRangeStart}&end=${this.dateRangeEnd}`;
    },
    annotationsUrl() {
      let url = `/api/annotations/?start_date=${this.dateRangeStart}&end_date=${this.dateRangeEnd}&no_page=1`;
      if (this.organizationSelected) {
        url += `&organization=${this.selectedOrganizationId}`;
      }
      return url;
    },
  },
  methods: {
    ...mapActions({
      showSnackbar: "showSnackbar",
      changeForceHideDateRangeSelector: "changeForceHideDateRangeSelector",
    }),
    formatInteger: formatInteger,
    async loadPlatforms() {
      if (this.selectedOrganizationId) {
        this.loading = true;
        let { response, error } = await this.http({ url: this.platformsURL });
        if (!error) {
          this.platforms = response.data.map((item) => {
            item.interests = createLoadingInterestRecord();
            item.title_count = "loading";
            return item;
          });

          await Promise.all([
            this.loadPlatformInterest(),
            this.loadPlatformTitleCount(),
            this.loadPlatformSushiCounts(),
            this.loadAnnotations(),
          ]);
        } else {
          this.showSnackbar({
            content: "Error loading platforms: " + error,
            color: "error",
          });
        }
        this.loading = false;
        this.$emit("loaded");
      }
    },
    async loadPlatformInterest() {
      let { response, error } = await this.http({
        url: this.platformInterestURL,
      });
      if (!error) {
        let pkToRow = {};
        for (let row of response.data) {
          pkToRow[row.platform] = row;
        }
        for (let platform of this.platforms) {
          let newData = pkToRow[platform.pk];
          if (newData) {
            platform["interests"] = newData;
          } else {
            platform.interests = createEmptyInterestRecord();
          }
        }
      } else {
        this.showSnackbar({
          content: "Error loading platform interest: " + error,
          color: "warning",
        });
      }
    },
    async loadPlatformTitleCount() {
      let { response, error } = await this.http({
        url: this.platformTitleCountURL,
      });
      if (!error) {
        let pkToRow = {};
        for (let row of response.data) {
          pkToRow[row.platform] = row;
        }
        for (let platform of this.platforms) {
          let newData = pkToRow[platform.pk];
          if (newData) {
            platform.title_count = newData.title_count;
          } else {
            platform.title_count = null;
          }
        }
      } else {
        this.showSnackbar({
          content: "Error loading platform title count: " + error,
          color: "warning",
        });
      }
    },
    async loadPlatformSushiCounts() {
      if (this.selectedOrganizationId) {
        let { response, error } = await this.http({
          url: `/api/organization/${this.selectedOrganizationId}/sushi-credentials-versions/`,
        });
        if (!error) {
          for (let platform of this.platforms) {
            let key = platform.pk.toString();
            if (key in response.data) {
              platform["sushi_credentials_versions"] = response.data[key];
            } else {
              platform["sushi_credentials_versions"] = {};
            }
          }
        } else {
          this.showSnackbar({
            content: "Error loading platforms: " + error,
            color: "error",
          });
        }
      }
    },
    async loadAnnotations() {
      this.annotations = {};
      let { response, error } = await this.http({ url: this.annotationsUrl });
      if (!error) {
        this.annotations = {};
        // populate the this.annotations object
        for (let annot of response.data.filter(
          (item) => item.platform != null,
        )) {
          if (!(annot.platform.pk in this.annotations)) {
            this.annotations[annot.platform.pk] = [];
          }
          this.annotations[annot.platform.pk].push(annot);
        }
        // assign annotations to individual platform
        for (let platform of this.platforms) {
          if (platform.pk in this.annotations) {
            platform["annotations"] = this.annotations[platform.pk];
          }
        }
      } else {
        await this.showSnackbar({
          content: "Error loading annotations: " + error,
          color: "error",
        });
      }
    },
    refreshAnnotations() {
      this.loadAnnotations();
    },
  },
  created() {
    this.loadPlatforms();
  },
  watch: {
    viewType: {
      handler() {
        this.changeForceHideDateRangeSelector({
          hide: this.viewType === "cost" ? true : false,
          route: this.$router.currentRoute.value.name,
        });
        this.$emit("view-type", this.viewType);
      },
      immediate: true,
    },
    platformsURL() {
      this.loadPlatforms();
    },
    dateRangeStart() {
      this.loadPlatforms();
    },
    dateRangeEnd() {
      this.loadPlatforms();
    },
  },
};
</script>
