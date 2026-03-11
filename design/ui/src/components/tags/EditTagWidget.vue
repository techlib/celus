<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<i18n lang="yaml" src="@/locales/dialog.yaml"></i18n>

<i18n lang="yaml">
en:
  tag_created: Tag was successfully created.
  tag_saved: Tag was successfully saved.

cs:
  tag_created: Štítek byl úspěšně vytvořen.
  tag_saved: Štítek byl úspěšně uložen.
</i18n>

<template>
  <v-sheet>
    <v-form v-model="valid">
      <v-card>
        <v-card-title class="px-7">{{ $t("labels.new_tag") }}</v-card-title>
        <v-card-text>
          <v-container fluid>
            <v-row>
              <v-col>
                <TagClassSelector
                  v-model="tagClass"
                  :disabled="tag !== null || fixedTagClass !== null"
                  allow-create
                  ref="classSelector"
                  :scope="scope"
                ></TagClassSelector>
              </v-col>
              <v-col>
                <v-text-field
                  v-model="name"
                  :label="$t('labels.tag_name')"
                  :rules="[rules.required]"
                ></v-text-field>
              </v-col>
            </v-row>
            <v-row>
              <v-col>
                <v-text-field
                  v-model="desc"
                  :label="$t('labels.description')"
                ></v-text-field>
              </v-col>
            </v-row>
            <!-- here would be access selectors, but we use the defaults from class instead -->
            <v-row>
              <v-col>
                <ColorEntry
                  v-model="bgColor"
                  :label="$t('labels.tag_color')"
                ></ColorEntry>
              </v-col>
              <v-col
                cols="6"
                class="align-start"
                style="display: flex; flex-direction: column; gap: 8px"
                v-if="tagClass"
              >
                <TagChip :tag="tagPreview" class="tag-chip-preview"></TagChip>
                <TagChip :tag="tagPreviewFull" show-class></TagChip>
              </v-col>
            </v-row>
          </v-container>
        </v-card-text>
        <v-card-actions>
          <v-spacer></v-spacer>
          <v-btn
            @click.stop="$emit('close', false)"
            color="defaultButton"
            variant="elevated"
            >{{ $t("actions.close") }}</v-btn
          >
          <v-btn
            color="primary"
            :disabled="!valid"
            @click="saveTag"
            class="ma-3"
            variant="elevated"
            >{{
              tag === null ? $t("actions.create") : $t("actions.save")
            }}</v-btn
          >
        </v-card-actions>
      </v-card>
    </v-form>
  </v-sheet>
</template>

<script>
import TagChip from "@/components/tags/TagChip";
import TagClassSelector from "@/components/tags/TagClassSelector";
import ColorEntry from "@/components/util/ColorEntry";
import { accessLevels } from "@/libs/tags";
import cancellation from "@/mixins/cancellation";
import formRulesMixin from "@/mixins/formRulesMixin";
import tagAccessLevels from "@/mixins/tagAccessLevels";
import tagColors from "@/mixins/tagColors";
import { mapActions, mapGetters } from "vuex";

export default {
  name: "EditTagWidget",
  components: {
    TagClassSelector,
    TagChip,
    ColorEntry,
  },
  mixins: [cancellation, formRulesMixin, tagAccessLevels, tagColors],

  props: {
    tag: { type: Object, required: false, default: null },
    fixedTagClass: { type: Object, required: false, default: null },
    scope: {
      type: String,
      validator(value) {
        return ["title", "platform", "organization"].includes(value);
      },
      required: false,
    },
  },

  data() {
    return {
      name: "",
      canSee: accessLevels.OWNER,
      canAssign: accessLevels.OWNER,
      tagClass: this.fixedTagClass,
      valid: false,
      justCreating: false,
      desc: "",
    };
  },

  computed: {
    ...mapGetters({
      selectedOrganization: "selectedOrganization",
    }),
    tagPreview() {
      if (!this.tagClass) {
        return null;
      }
      let data = {
        tag_class: this.tagClass.pk,
        name: this.name,
        text_color: this.textColor,
        bg_color: this.bgColor,
        desc: this.desc,
        can_see: this.canSee,
        can_assign: this.canAssign,
      };
      if (
        [accessLevels.ORG_USERS, accessLevels.ORG_ADMINS].includes(
          this.canAssign,
        ) ||
        [accessLevels.ORG_USERS, accessLevels.ORG_ADMINS].includes(this.canSee)
      ) {
        data.owner_org = this.selectedOrganization?.pk;
      }
      return data;
    },
    tagPreviewFull() {
      if (this.tagClass) {
        return {
          ...this.tagPreview,
          tag_class: this.tagClass,
        };
      }
      return null;
    },
  },

  methods: {
    ...mapActions({ showSnackbar: "showSnackbar" }),
    async saveTag() {
      this.justCreating = true;
      let reply;
      if (this.tag) {
        // we have a tag, we will be patching it
        reply = await this.http({
          url: `/api/tags/tag/${this.tag.pk}/`,
          method: "patch",
          data: this.tagPreview,
        });
      } else {
        // creating new tag
        reply = await this.http({
          url: "/api/tags/tag/",
          method: "post",
          data: this.tagPreview,
        });
      }
      if (!reply.error) {
        this.showSnackbar({
          content:
            this.tag === null ? this.$t("tag_created") : this.$t("tag_saved"),
          color: "success",
        });
        this.$emit("saved", reply.response.data);
      }
    },
    clearName() {
      this.name = "";
      this.desc = "";
    },
    changeTag() {
      if (this.tag) {
        this.bgColor = this.tag.bg_color;
        this.name = this.tag.name;
        this.desc = this.tag.desc;
        this.tagClass = this.tag.tag_class;
        this.canAssign = this.tag.can_assign;
        this.canSee = this.tag.can_see;
      }
    },
    async reload() {
      if (this.$refs.classSelector) {
        await this.$refs.classSelector.reload();
      }
    },
  },

  mounted() {
    this.changeTag();
  },

  watch: {
    tag() {
      this.changeTag();
    },
    tagClass: {
      immediate: true,
      handler() {
        if (!this.tag && this.tagClass) {
          // update some stuff to the defaults of the tag class
          this.bgColor = this.tagClass.bg_color;
          this.canSee = this.tagClass.default_tag_can_see;
          this.canAssign = this.tagClass.default_tag_can_assign;
        }
      },
    },
  },
};
</script>

<style lang="scss" scoped>
.tag-chip-preview {
  max-width: fit-content;
}
</style>
