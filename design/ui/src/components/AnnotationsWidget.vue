<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<i18n lang="yaml">
en:
  add: Add annotation
  edit: Edit annotation
  cannot_edit: Your privileges do not allow editing of this annotation

cs:
  add: Přidat poznámku
  edit: Upravit poznámku
  cannot_edit: Vaše oprávnění neumožňují editaci této poznámky
</i18n>

<template>
  <div v-if="annotations.length">
    <v-expansion-panels v-model="panel" multiple variant="accordion">
      <v-expansion-panel v-for="annot in annotations" :key="annot.pk">
        <v-expansion-panel-title>
          <span>
            <v-icon
              :color="annot.level === 'important' ? 'warning' : 'info'"
              class="mr-3"
              size="small"
              :icon="
                annot.level === 'important'
                  ? 'fa fa-exclamation-triangle'
                  : 'fa fa-info-circle'
              "
            ></v-icon>

            <v-tooltip
              v-if="annot.short_message || annot.message"
              location="bottom right"
            >
              <template #activator="{ props }">
                <span v-bind="props">{{ annot.subject }}</span>
              </template>
              <div>
                <div v-if="annot.short_message">
                  {{ shortenText(annot.short_message) }}
                </div>
                <div v-if="annot.message">{{ shortenText(annot.message) }}</div>
              </div>
            </v-tooltip>
            <span v-else>{{ annot.subject }}</span>
          </span>
        </v-expansion-panel-title>
        <v-expansion-panel-text>
          <v-row>
            <v-col>
              <table class="overview">
                <tr v-if="annot.platform">
                  <td v-text="$t('platform') + ':'" class="pr-2"></td>
                  <th v-text="annot.platform.name"></th>
                </tr>
                <tr v-if="annot.organization">
                  <td v-text="$t('organization') + ':'" class="pr-2"></td>
                  <th v-text="annot.organization.name"></th>
                </tr>
                <tr v-if="annot.start_date">
                  <td
                    v-text="$t('title_fields.start_date') + ':'"
                    class="pr-2"
                  ></td>
                  <th v-text="annot.start_date"></th>
                </tr>
                <tr v-if="annot.end_date">
                  <td
                    v-text="$t('title_fields.end_date') + ':'"
                    class="pr-2"
                  ></td>
                  <th v-text="annot.end_date"></th>
                </tr>
              </table>
              <p v-if="annot.short_message" class="pt-2">
                {{ annot.short_message }}
              </p>
              <p v-text="annot.message" v-if="annot.message"></p>
            </v-col>
            <v-col cols="auto" v-if="allowAdd">
              <v-tooltip location="bottom" v-if="annot.can_edit">
                <template v-slot:activator="{ props }">
                  <v-btn
                    color="blue"
                    fab
                    dark
                    size="small"
                    v-bind="props"
                    icon="fas fa-edit"
                    @click="startEditAnnotation(annot)"
                    ><v-icon size="small"></v-icon
                  ></v-btn>
                </template>
                {{ $t("edit") }}
              </v-tooltip>
              <v-tooltip v-else location="bottom">
                <template v-slot:activator="{ props }">
                  <span v-bind="props">
                    <v-btn disabled fab size="small"
                      ><v-icon size="small">fa-edit</v-icon></v-btn
                    >
                  </span>
                </template>
                {{ $t("cannot_edit") }}
              </v-tooltip>
            </v-col>
          </v-row>
        </v-expansion-panel-text>
      </v-expansion-panel>
    </v-expansion-panels>
    <div v-if="allowAdd">
      <v-dialog v-model="showAddDialog" max-width="1240px">
        <v-card>
          <v-card-title>{{ $t("edit") }}</v-card-title>
          <v-card-text>
            <AnnotationCreateModifyWidget
              :platform="platform"
              :annotation="selectedAnnotation"
              :fix-platform="fixPlatform"
              @saved="annotationSaved()"
              @cancel="cancelEdit()"
              @deleted="annotationSaved()"
            ></AnnotationCreateModifyWidget>
          </v-card-text>
        </v-card>
      </v-dialog>
    </div>
  </div>
</template>

<script>
import axios from "axios";
import { mapActions, mapGetters, mapState } from "vuex";
import AnnotationCreateModifyWidget from "./AnnotationCreateModifyWidget";

export default {
  name: "AnnotationsWidget",
  components: {
    AnnotationCreateModifyWidget,
  },
  props: {
    platform: { required: false, type: Object },
    allowAdd: { required: false, default: false, type: Boolean },
    fixPlatform: { type: Boolean, default: false },
  },
  data() {
    return {
      annotations: [],
      panel: [],
      showAddDialog: false,
      selectedAnnotation: null,
    };
  },
  computed: {
    ...mapState({
      selectedOrganizationId: "selectedOrganizationId",
    }),
    ...mapGetters({
      dateRangeStart: "dateRangeStartText",
      dateRangeEnd: "dateRangeEndText",
      organizationSelected: "organizationSelected",
    }),
    annotationsUrl() {
      let url = `/api/annotations/?start_date=${this.dateRangeStart}&end_date=${this.dateRangeEnd}&no_page=1`;
      if (this.organizationSelected) {
        url += `&organization=${this.selectedOrganizationId}`;
      }
      if (this.platform) {
        url += `&platform=${this.platform.pk}`;
      } else {
        url += "&platform=null";
      }
      return url;
    },
  },
  methods: {
    ...mapActions({
      showSnackbar: "showSnackbar",
    }),
    async fetchAnnotations() {
      this.annotations = [];
      try {
        let response = await axios.get(this.annotationsUrl);
        this.annotations = response.data;
        this.$emit("loaded", { count: this.annotations.length });
      } catch (error) {
        this.showSnackbar({
          content: "Error loading annotations: " + error,
          color: "error",
        });
      }
    },
    annotationSaved() {
      this.showAddDialog = false;
      this.selectedAnnotation = null;
      this.fetchAnnotations();
    },
    cancelEdit() {
      this.showAddDialog = false;
      this.selectedAnnotation = null;
    },
    startEditAnnotation(annot) {
      this.selectedAnnotation = annot;
      this.showAddDialog = true;
    },
    shortenText(text, length = 120) {
      if (text.length > length) {
        return text.substring(0, length) + "…";
      }
      return text;
    },
  },
  mounted() {
    this.fetchAnnotations();
  },
  watch: {
    annotationsUrl() {
      this.fetchAnnotations();
    },
  },
};
</script>

<style scoped>
/* Let hover reach children (e.g. tooltip) - Vuetify 3 overlay blocks pointer events */
.v-expansion-panel-title :deep(.v-expansion-panel-title__overlay) {
  pointer-events: none;
}
</style>
