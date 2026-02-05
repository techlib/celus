<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<i18n lang="yaml">
en:
  confirm_tag_delete: Confirm tag delete
  delete_tag_item_count: Do you want to delete tag "{tag}" used by {count} item? | Do you wan't to delete tag "{tag}" used by {count} items?
  tag_delete_success: Tag "{tag}" was successfully deleted
  confirm_tag_class_delete: Confirm tag class delete
  delete_tag_class_tag_count: Do you want to delete tag class "{name}" with {count} tag? | Do you want to delete tag class "{name}" with {count} tags?
  tag_class_delete_success: Tag class "{tag_class}" was successfully deleted
  performance_warning: In order to optimize performance when many tags are shown, only the text of the tags is shown, not a full preview.
  show_system_tags: Show system tags
  tag_class_hidden: Tags from this class will not be shown when listing tagged items, such as titles. Click to toggle.
  tag_class_visible: Tags from this class will be shown when listing tagged items, such as titles. Click to toggle.

cs:
  confirm_tag_delete: Potvrzení smazání štítku
  delete_tag_item_count: Opravdu chcete smazat štítek "{tag}" použitý u {count} položky? | Opravdu chcete smazat štítek "{tag}" použitý u {count} položek?
  tag_delete_success: Štítek "{tag}" byl úspěšně smazán
  confirm_tag_class_delete: Potvrzení smazání typu štítků
  delete_tag_class_tag_count: Opravdu chcete smazat typ štítků "{name}" s {count} štítkem? | Opravdu chcete smazat typ štítků "{name}" s {count} štítky?
  tag_class_delete_success: Typ štítků "{tag_class}" byl úspěšně smazán
  performance_warning: Pro optimalizaci výkonu, když je zobrazeno mnoho štítků, je zobrazen pouze text štítku, nikoliv plný náhled.
  show_system_tags: Zobrazit systémové štítky
  tag_class_hidden: Tento typ štítků nebude zobrazen při výpisu položek se štítky, například titulů. Kliknutím přepnete.
  tag_class_visible: Tento typ štítků bude zobrazen při výpisu položek se štítky, například titulů. Kliknutím přepnete.
</i18n>

<template>
  <div v-resize="updateWindowWidth">
    <v-skeleton-loader
      v-if="loading || tagClassesLoading"
      type="table"
    ></v-skeleton-loader>
    <v-data-table
      v-else
      :items="filteredTagClasses"
      :headers="tagClassesHeaders"
      item-value="pk"
      density="comfortable"
      expand-on-click
      :row-props="tagClassRowProps"
      hide-default-footer
      :items-per-page="-1"
      :page="1"
      v-model:sort-by="orderBy"
    >
      <template #top>
        <v-row v-if="optimizePerformance">
          <v-col cols="12" class="pb-0">
            <v-alert type="info" density="compact" variant="text">
              {{ $t("performance_warning") }}
            </v-alert>
          </v-col>
        </v-row>
        <v-row class="d-flex align-center">
          <v-col class="align-self-center" cols="auto">
            <AddTagClassButton
              color="defaultButton"
              @saved="fetchTagClasses()"
            ></AddTagClassButton>
          </v-col>
          <v-col class="align-self-center" cols="auto">
            <AddTagButton
              @saved="fetchTags()"
              flat
              color="primary"
            ></AddTagButton>
          </v-col>
          <v-spacer></v-spacer>
          <v-col cols="auto" class="mt-4">
            <v-switch
              v-model="showSystemTags"
              :label="$t('show_system_tags')"
              color="primary"
              density="comfortable"
            ></v-switch>
          </v-col>
          <v-col cols="2">
            <v-select
              :items="tagScopes"
              v-model="tagScope"
              density="comfortable"
              :label="$t('labels.tag_scope')"
            ></v-select>
          </v-col>
          <!-- the following switch is probably not very useful, let's turn off -->
          <!--v-col cols="auto">
            <v-switch
              v-model="groupByClass"
              :label="$t('labels.group_by_class')"
            />
          </v-col-->
          <v-col>
            <v-text-field
              v-model="search"
              clearable
              density="comfortable"
              :label="$t('labels.search')"
            ></v-text-field>
          </v-col>
        </v-row>
      </template>
      <template
        #item.data-table-expand="{ internalItem, isExpanded, toggleExpand }"
      >
        <v-icon size="x-small" class="pl-4 d-flex align-center">{{
          isExpanded(internalItem) ? "fa fa-minus" : "fa fa-plus"
        }}</v-icon>
      </template>

      <template #item.scope="{ item }">
        <TagClassScopeWidget
          v-if="item && item.scope"
          :scope="item.scope"
          icon-color="#a0a0a0"
          class="opacity-70"
        ></TagClassScopeWidget>
      </template>

      <template #expanded-row="{ columns, item }">
        <tr>
          <td :colspan="columns.length">
            <v-data-table
              class="tag_table w-100 mb-2"
              hide-default-footer
              :headers="headersForTags(filteredTagsForClass(item))"
              :items="filteredTagsForClass(item)"
              item-key="pk"
              item-value="name"
              density="comfortable"
              :items-per-page="-1"
              :page="1"
            >
              <template #item.name="{ item }" v-if="optimizePerformance">
                <span
                  class="fa fa-tag pe-1"
                  :style="{ color: item.bg_color }"
                ></span>
                {{ item.name }}
              </template>
              <template #item.name="{ item }" v-else>
                <TagChip :tag="item" link></TagChip>
              </template>
              <template #item.can_see="{ item }">
                <v-tooltip v-if="shouldShowOwnerOrg(item)" location="bottom">
                  <template #activator="{ props }">
                    <span v-bind="props" class="text-caption">
                      {{ tagAccessLevelToText[item.can_see] }}
                    </span>
                  </template>
                  {{ ownerOrgName(item.owner_org) }}
                </v-tooltip>
                <span v-else class="text-caption">
                  {{ tagAccessLevelToText[item.can_see] }}
                </span>
              </template>
              <template #item.can_assign="{ item }">
                <v-tooltip v-if="shouldShowOwnerOrg(item)" location="bottom">
                  <template #activator="{ props }">
                    <span v-bind="props" class="text-caption">
                      {{ tagAccessLevelToText[item.can_assign] }}
                    </span>
                  </template>
                  {{ ownerOrgName(item.owner_org) }}
                </v-tooltip>
                <span class="text-caption" v-else>{{
                  tagAccessLevelToText[item.can_assign]
                }}</span>
              </template>
              <template #item.actions="{ item }">
                <template
                  v-if="
                    !isSystemTag(item) &&
                    item.user_can_modify &&
                    visibleActionsForConsortialAdmin(item)
                  "
                >
                  <v-btn
                    @click="editTag(item)"
                    size="small"
                    icon
                    density="comfortable"
                    variant="text"
                    color="lighterIcons"
                  >
                    <v-icon size="small">fa fa-edit</v-icon>
                  </v-btn>
                  <v-btn
                    @click="deleteTag(item)"
                    size="small"
                    density="comfortable"
                    icon
                    color="lighterIcons"
                    variant="text"
                  >
                    <v-icon size="small">fa fa-trash</v-icon>
                  </v-btn>
                </template>
                <span
                  v-else-if="shouldShowOwnerOrg(item)"
                  class="text-caption opacity-70"
                >
                  {{ ownerOrgName(item.owner_org) }}
                </span>
              </template>
            </v-data-table>
          </td>
        </tr>
      </template>

      <template #item.actions="{ item }">
        <v-btn
          v-if="
            item &&
            item.user_can_modify &&
            visibleActionsForConsortialAdmin(item)
          "
          size="small"
          density="comfortable"
          icon
          color="lighterIcons"
          variant="text"
          @click="editClass(item.pk)"
        >
          <v-icon size="small">fas fa-edit</v-icon>
        </v-btn>
        <v-btn
          v-if="
            item &&
            item.user_can_modify &&
            visibleActionsForConsortialAdmin(item)
          "
          size="small"
          density="comfortable"
          color="lighterIcons"
          icon
          variant="text"
          @click="deleteClass(item.pk)"
        >
          <v-icon size="small">fa fa-trash</v-icon>
        </v-btn>
        <v-tooltip
          location="bottom"
          max-width="600px"
          :key="'class-' + item.pk"
        >
          <template #activator="{ props }">
            <v-btn
              size="small"
              icon
              @click="hideClass(item.pk)"
              v-bind="props"
              variant="text"
              color="lighterIcons"
              density="comfortable"
            >
              <v-icon size="small">{{
                item.hidden ? "fas fa-eye-slash" : "fas fa-eye"
              }}</v-icon>
            </v-btn>
          </template>
          <span>{{
            item.hidden ? $t("tag_class_hidden") : $t("tag_class_visible")
          }}</span>
        </v-tooltip>
        <v-tooltip
          location="bottom"
          max-width="600px"
          v-if="
            canCreateTagsInClass(item.pk) &&
            visibleActionsForConsortialAdmin(item)
          "
        >
          <template #activator="{ props }">
            <AddTagButton
              v-bind="props"
              :tag-class="item"
              icon
              small
              comfortable
              color="lighterIcons"
              text
              @saved="fetchTags()"
            ></AddTagButton>
          </template>
          {{ $t("labels.new_tag") }}
        </v-tooltip>
      </template>
    </v-data-table>
    <v-dialog v-model="showEditDialog" max-width="720px">
      <EditTagWidget
        :tag="editedTag"
        @close="showEditDialog = false"
        @saved="onSave()"
        ref="tagEditWidget"
      ></EditTagWidget>
    </v-dialog>
    <v-dialog v-model="showClassEditDialog" max-width="720px">
      <EditTagClassWidget
        :tag-class="editedTagClass"
        @close="showClassEditDialog = false"
        @saved="onClassSave()"
      ></EditTagClassWidget>
    </v-dialog>
  </div>
</template>

<script>
import AddTagButton from "@/components/tags/AddTagButton";
import AddTagClassButton from "@/components/tags/AddTagClassButton";
import EditTagClassWidget from "@/components/tags/EditTagClassWidget";
import EditTagWidget from "@/components/tags/EditTagWidget";
import TagChip from "@/components/tags/TagChip";
import TagClassScopeWidget from "@/components/tags/TagClassScopeWidget";
import { accessLevels } from "@/libs/tags";
import cancellation from "@/mixins/cancellation";
import stateTracking from "@/mixins/stateTracking";
import tagAccessLevels from "@/mixins/tagAccessLevels";
import { mapActions } from "vuex";

export default {
  name: "TagListWidget",
  components: {
    TagClassScopeWidget,
    EditTagClassWidget,
    AddTagClassButton,
    EditTagWidget,
    AddTagButton,
    TagChip,
  },
  mixins: [cancellation, tagAccessLevels, stateTracking],

  props: {
    performanceThreshold: {
      // if the number of tags is above this, we don't show the tag chips
      // and try to optimize the performance
      type: Number,
      default: 200,
    },
  },

  data() {
    return {
      tags: [],
      loading: false,
      search: "",
      editedTag: null,
      showEditDialog: false,
      tagScope: "",
      tagClasses: [],
      tagClassesLoading: false,
      editedTagClass: null,
      showClassEditDialog: false,
      showSystemTags: false,
      showPermissionColumns:
        typeof window !== "undefined" ? window.innerWidth > 700 : true,
      // table state
      orderBy: [{ key: null, order: "asc" }],
      // state tracking support
      watchedAttrs: [
        {
          name: "orderBy",
          type: Array,
        },
        {
          name: "search",
          type: String,
        },
        {
          name: "tagScope",
          type: String,
        },
        {
          name: "showSystemTags",
          type: Boolean,
        },
      ],
    };
  },

  computed: {
    headers() {
      return this.headersForTags(this.visibleTags);
    },
    tagClassesHeaders() {
      return [
        { key: "data-table-expand" },
        {
          title: this.$i18n.t("labels.tag_class_name"),
          value: "name",
          key: "name",
          groupable: false,
        },
        {
          title: this.$i18n.t("labels.tag_scope"),
          value: "scope",
          key: "scope",
          groupable: false,
        },
        {
          title: this.$i18n.t("title_fields.actions"),
          value: "actions",
          groupable: false,
          sortable: false,
          align: "end",
        },
      ];
    },
    visibleTags() {
      let out = this.tags;
      if (this.tagScope) {
        out = out.filter((tag) => tag.tag_class.scope === this.tagScope);
      }
      if (!this.showSystemTags) {
        out = out.filter((tag) => tag.can_assign !== accessLevels.SYSTEM);
      }
      return out;
    },
    visibleTagClasses() {
      let out = this.tagClasses;
      if (this.tagScope) {
        out = out.filter((tc) => tc.scope === this.tagScope);
      }
      if (!this.showSystemTags) {
        out = out.filter((tc) => tc.can_create_tags !== accessLevels.SYSTEM);
      }
      return out;
    },
    tagScopes() {
      return [
        { value: "", title: this.$t("labels.all_tags") },
        { value: "title", title: this.$t("title") },
        { value: "platform", title: this.$t("platform") },
        { value: "organization", title: this.$t("organization") },
      ];
    },
    classIdToObj() {
      let map = new Map();
      this.tags.forEach((tag) => map.set(tag.tag_class.pk, tag.tag_class));
      this.tagClasses.forEach((tc) => map.set(tc.pk, tc));
      return map;
    },
    optimizePerformance() {
      return this.visibleTags.length > this.performanceThreshold;
    },
    filteredTagClasses() {
      let out = this.visibleTagClasses || [];
      const q = (this.search || "").trim().toLowerCase();
      if (!q) {
        return out;
      }
      const classIdsWithMatchingTags = new Set(
        (this.visibleTags || [])
          .filter(
            (t) =>
              (t?.name || "").toLowerCase().includes(q) &&
              t?.tag_class?.pk != null,
          )
          .map((t) => t.tag_class.pk),
      );

      return out.filter((tc) => {
        const classText = tc?.name.toLowerCase();
        return classText.includes(q) || classIdsWithMatchingTags.has(tc?.pk);
      });
    },
  },

  methods: {
    ...mapActions({ showSnackbar: "showSnackbar" }),
    isSystemTag(tag) {
      return tag?.can_assign === accessLevels.SYSTEM;
    },
    hasAnyTagActionsForTags(tags) {
      return (tags || []).some(
        (t) =>
          t?.user_can_modify &&
          this.visibleActionsForConsortialAdmin(t) &&
          !this.isSystemTag(t),
      );
    },
    tagClassUsesOrganizationColumn(tagClass) {
      const tags = this.filteredTagsForClass(tagClass);
      const hasAnyNonSystemTags = (tags || []).some(
        (t) => !this.isSystemTag(t),
      );
      return !this.hasAnyTagActionsForTags(tags) && hasAnyNonSystemTags;
    },
    shouldShowOwnerOrg(tag) {
      return (
        tag?.owner_org != null &&
        !this.isSystemTag(tag) &&
        this.tagClassUsesOrganizationColumn(tag?.tag_class)
      );
    },
    headersForTags(tags) {
      const hasAnyTagActions = this.hasAnyTagActionsForTags(tags);
      const hasAnyNonSystemTags = (tags || []).some(
        (t) => !this.isSystemTag(t),
      );
      const showOrgColumn = !hasAnyTagActions && hasAnyNonSystemTags;
      return [
        {
          title: this.$i18n.t("labels.tag_name"),
          value: "name",
          key: "name",
          groupable: false,
          width: "60%",
        },
        ...(this.showPermissionColumns
          ? [
              {
                title: this.$i18n.t("labels.tag_can_see"),
                value: "can_see",
                key: "can_see",
                groupable: false,
                sortable: false,
                width: "15%",
              },
              {
                title: this.$i18n.t("labels.tag_can_assign"),
                value: "can_assign",
                key: "can_assign",
                groupable: false,
                sortable: false,
                width: "15%",
              },
            ]
          : []),
        {
          title: hasAnyTagActions
            ? this.$i18n.t("title_fields.actions")
            : showOrgColumn
              ? this.$t("organization")
              : "",
          value: "actions",
          groupable: false,
          sortable: false,
          align: "end",
          width: "10%",
        },
      ];
    },
    ownerOrgName(ownerOrgId) {
      if (ownerOrgId == null) return "";
      const organizations = this.$store?.state?.organizations || null;
      const org = organizations ? organizations[ownerOrgId] : null;
      if (!org) return String(ownerOrgId);
      return org.name;
    },
    visibleActionsForConsortialAdmin(item) {
      const user = this.$store?.state?.user || {};
      if (
        user.is_admin_of_master_organization ||
        user.is_user_of_master_organization ||
        user.is_superuser
      ) {
        return item?.owner_org == null;
      }
      return true;
    },
    updateWindowWidth() {
      if (typeof window === "undefined") return;
      this.showPermissionColumns = window.innerWidth > 700;
    },
    tagClassRowProps() {
      return { class: "group_header" };
    },
    async fetchTags() {
      this.loading = true;
      this.tags = [];
      let reply = await this.http({ url: "/api/tags/tag/" });
      this.loading = false;
      if (!reply.error) {
        this.tags = reply.response.data;
        this.tags.forEach(
          (item) =>
            (item._group_sorter = `${item.tag_class.name}-${item.tag_class.pk}`),
        );
      }
    },
    async fetchTagClasses() {
      this.tagClassesLoading = true;
      // load tag classes for which user can create tags
      // and tag classes that have at least one tag which is visible
      // for the user (e.g. system tags)
      const reply = await this.http({
        url: "/api/tags/tag-class/visible-tags/?include_managed=true",
      });
      this.tagClassesLoading = false;
      if (!reply.error) {
        this.tagClasses = reply.response.data;
      }
    },
    editTag(tag) {
      this.editedTag = tag;
      if (this.$refs.tagEditWidget) {
        this.$refs.tagEditWidget.reload();
      }
      this.showEditDialog = true;
    },
    editClass(clsId) {
      this.editedTagClass = this.classIdToObj.get(clsId);
      this.showClassEditDialog = true;
    },
    async deleteTag(tag) {
      const reply = await this.http({
        url: `/api/tags/tag/${tag.pk}/${tag.tag_class.scope}/`,
      });
      if (!reply.error) {
        const goOn = await this.$confirm(
          this.$tc("delete_tag_item_count", reply.response.data.count, {
            count: reply.response.data.count,
            tag: tag.name,
          }),
          {
            title: this.$t("confirm_tag_delete"),
            buttonTrueText: this.$t("actions.delete"),
            buttonFalseText: this.$t("actions.cancel"),
            color: "warning",
            icon: "fa fa-warning",
          },
        );
        if (goOn) {
          const reply = await this.http({
            url: `/api/tags/tag/${tag.pk}/`,
            method: "delete",
          });
          if (!reply.error) {
            this.showSnackbar({
              content: this.$t("tag_delete_success", { tag: tag.name }),
              color: "success",
            });
            this.tags = this.tags.filter((item) => item.pk !== tag.pk);
          }
        }
      }
    },
    async deleteClass(clsId) {
      const cls = this.classIdToObj.get(clsId);
      // This is probably a timing/stale-state issue, can you try with it?
      if (!cls) {
        console.warn("tag class not found", clsId);
        return;
      }
      const tagCount = this.tags.filter(
        (tag) => tag.tag_class.pk === cls.pk,
      ).length;
      const goOn = await this.$confirm(
        this.$tc("delete_tag_class_tag_count", tagCount, {
          name: cls.name,
          count: tagCount,
        }),
        {
          title: this.$t("confirm_tag_class_delete"),
          buttonTrueText: this.$t("actions.delete"),
          buttonFalseText: this.$t("actions.cancel"),
          color: "warning",
          icon: "fa fa-warning",
        },
      );
      if (goOn) {
        const reply = await this.http({
          url: `/api/tags/tag-class/${cls.pk}/`,
          method: "delete",
        });
        if (!reply.error) {
          this.showSnackbar({
            content: this.$t("tag_class_delete_success", {
              tag_class: cls.name,
            }),
            color: "success",
          });
          this.tags = this.tags.filter((item) => item.tag_class.pk !== cls.pk);
          this.tagClasses = this.tagClasses.filter(
            (item) => item.pk !== cls.pk,
          );
        }
      }
    },
    async onSave() {
      this.editedTag = null;
      this.showEditDialog = false;
      await this.fetchTags();
    },
    async onClassSave() {
      this.editedTagClass = null;
      this.showClassEditDialog = false;
      await Promise.all([this.fetchTags(), this.fetchTagClasses()]);
    },
    async hideClass(clsId) {
      const nowHidden = this.classIdToObj.get(clsId).hidden;
      let result = await this.http({
        url: `/api/tags/tag-class/${clsId}/hide/`,
        method: "post",
        data: { hidden: !nowHidden },
      });
      if (!result.error) {
        for (let tc of this.tagClasses) {
          if (tc.pk === clsId) {
            tc.hidden = result.response.data.hidden;
            break;
          }
        }
      }
    },
    canCreateTagsInClass(group) {
      return (
        this.classIdToObj.has(group) &&
        this.classIdToObj.get(group).user_score >=
          this.classIdToObj.get(group).can_create_tags
      );
    },
    filteredTagsForClass(tagClass) {
      const clsPk = tagClass.pk;
      const q = (this.search || "").trim().toLowerCase();
      const classMatches = q
        ? (tagClass.name || "").toLowerCase().includes(q)
        : false;

      let out = this.visibleTags.filter((tag) => tag.tag_class.pk === clsPk);
      if (!q || classMatches) {
        return out;
      }
      return out.filter((tag) => (tag.name || "").toLowerCase().includes(q));
    },
  },

  mounted() {
    this.updateWindowWidth();
    this.fetchTags();
    this.fetchTagClasses();
  },
};
</script>

<style scoped lang="scss">
.tag {
  padding: 0.5rem 0.75rem;
  border-radius: 1.5rem;

  span.fa {
    font-size: 0.75rem;
  }
}
:deep(.group_header) {
  background: #eeeeeeee !important;
}

.group_column {
  width: 30px;
  padding-right: 0 !important;
}

.tag_column {
  padding-left: 0px !important;
}
</style>
