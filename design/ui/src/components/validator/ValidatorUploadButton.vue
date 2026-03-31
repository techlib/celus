<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<i18n lang="yaml">
en:
  validator_upload_title: Upload to COUNTER Validator
  validator_intro: |
    The COUNTER Validator is a service provided by COUNTER to validate COUNTER reports. It is provided free of charge to the community.
    Before first use, you need to register and then generate an API key under the 'Settings' menu which will allow you to upload reports
    to the validator from CELUS.
  validator_link_text: You can find the Validator at {validator_link}.
  validator_uploading: Uploading…
  validator_api_key_invalid: The API key should have a 8 character prefix and a 48 character suffix separated by a dot.
  save_validator_api_key: Save API key
  no_validator_api_key_text: No API key found. Please enter an API key to upload the data to the validator.
  validator_api_key_label: Enter your COUNTER Validator API key
  validator_api_key_update_label: Enter a new COUNTER Validator API key
  validator_api_key_saved_success: API key saved successfully, performing upload...
  validator_upload_success: Upload successful. The following link will take you to the validator result for this upload.
  validator_upload_error: Upload failed. The following error occurred.
  validator_upload_description: Upload the data to the COUNTER Validator to check it for potential errors.
  update_validator_api_key: Update API key

cs:
  validator_upload_title: Nahrát do COUNTER Validátoru
  validator_intro: |
    COUNTER Validátor je služba poskytovaná COUNTER pro kontrolu COUNTER reportů. Je poskytována zdarma komunitě.
    Před prvním použitím je nutné se registrovat a pak pod položkou 'Settings' v menu vygenerovat API klíč, který umožní nahrávat
    reporty do Validátoru z CELUSu.
  validator_link_text: Validátor najdete na {validator_link}.
  validator_uploading: Nahrává se…
  validator_api_key_invalid: API klíč by měl mít 8 znaků prefix a 48 znaků suffix oddělený tečkou.
  save_validator_api_key: Uložit API klíč
  no_validator_api_key_text: Nebyl nalezen API klíč. Zadejte API klíč pro nahrání dat do Validátoru.
  validator_api_key_label: Zadejte API klíč COUNTER Validátoru
  validator_api_key_update_label: Zadejte nový API klíč COUNTER Validátoru
  validator_api_key_saved_success: API klíč byl úspěšně uložen, provádí se nahrávání...
  validator_upload_success: Nahrávání bylo úspěšné. Následující odkaz vás přesměruje na výsledek Validátoru pro tento soubor.
  validator_upload_error: Nahrávání se nezdařilo. Následující chyba se stala.
  validator_upload_description: Nahrát data do COUNTER Validátoru pro kontrolu potenciálních chyb.
  update_validator_api_key: Aktualizovat API klíč
</i18n>

<template>
  <v-btn
    @click="open"
    :color="color"
    icon
    variant="text"
    :size="size"
    density="comfortable"
  >
    <v-tooltip location="bottom" activator="parent">
      <div class="font-weight-bold">{{ $t("validator_upload_title") }}</div>
      <div>{{ $t("validator_upload_description") }}</div>
    </v-tooltip>
    <v-icon :size="size">fa fa-upload</v-icon>
  </v-btn>
  <v-dialog v-model="dialogOpen" :persistent="uploading" :max-width="maxWidth">
    <v-card>
      <v-card-title>{{ $t("validator_upload_title") }}</v-card-title>
      <v-card-text class="pb-2">
        <!-- Loading indicator -->
        <div
          v-if="uploading || checkingHasValidatorApiKey"
          class="d-flex flex-column align-center justify-center py-8"
        >
          <v-progress-circular
            indeterminate
            color="primary"
            size="56"
            width="5"
          />
        </div>
        <!-- no validator API key, we ask the user to supply it -->
        <div v-else-if="!hasValidatorApiKey" class="py-2">
          <p class="mb-2">{{ $t("validator_intro") }}</p>
          <p class="mb-8">
            <i18n-t keypath="validator_link_text" tag="span">
              <template #validator_link>
                <a
                  :href="counterValidatorUrl"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {{ counterValidatorUrl }}
                </a>
              </template>
            </i18n-t>
          </p>
          <v-form
            v-model="validatorApiKeyFormValid"
            @submit.prevent="saveValidatorApiKey"
          >
            <v-text-field
              v-model="validatorApiKey"
              :label="$t('validator_api_key_label')"
              :rules="validatorApiKeyRules"
              required
              class="mb-8"
            />
            <v-btn
              @click="saveValidatorApiKey"
              variant="elevated"
              color="primary"
              class="mb-3 mr-4"
              :disabled="!validatorApiKeyFormValid"
            >
              {{ $t("save_validator_api_key") }}
            </v-btn>
          </v-form>
        </div>
        <!-- resulting validation URL -->
        <div v-else-if="validationUrl" class="py-2">
          <p class="mb-4">
            <v-icon color="success" class="mb-1 me-2" size="small"
              >fa fa-check-circle</v-icon
            >
            {{ $t("validator_upload_success") }}
          </p>
          <a
            :href="validationUrl"
            target="_blank"
            rel="noopener noreferrer"
            class="text-break d-inline-block"
          >
            {{ validationUrl }}
          </a>
        </div>
        <div v-else-if="uploadError" class="py-2">
          <p class="mb-8">
            <v-icon color="error" class="mb-1" size="small"
              >fa fa-exclamation-circle</v-icon
            >
            {{ $t("validator_upload_error") }}
          </p>
          <pre class="mb-2 text-error">{{ uploadError }}</pre>
          <!-- if the error is because the API key is not authorized, we ask the user to update it -->
          <p v-if="uploadError.includes('not authorized')" class="mb-2">
            <v-form
              v-model="validatorApiKeyFormValid"
              @submit.prevent="updateValidatorApiKey"
            >
              <v-text-field
                v-model="validatorApiKey"
                :label="$t('validator_api_key_update_label')"
                :rules="validatorApiKeyRules"
                required
                class="mb-8"
              />
              <v-btn
                @click="updateValidatorApiKey"
                variant="elevated"
                color="primary"
                class="mb-3 mr-4"
                :disabled="!validatorApiKeyFormValid"
              >
                {{ $t("update_validator_api_key") }}
              </v-btn>
            </v-form>
          </p>
        </div>
      </v-card-text>
      <v-card-actions>
        <v-spacer></v-spacer>
        <v-btn
          :disabled="uploading"
          @click="close"
          variant="elevated"
          color="defaultButton"
          class="mb-3 mr-4"
        >
          {{ $t("actions.close") }}
        </v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script>
import cancellation from "@/mixins/cancellation";
import { mapActions, mapGetters } from "vuex";

export default {
  name: "ValidatorUploadButton",

  mixins: [cancellation],

  emits: ["success", "error"],

  props: {
    // either fetchAttemptId or mduId is required
    fetchAttemptId: {
      type: Number,
      required: false,
    },
    mduId: {
      type: Number,
      required: false,
    },
    color: {
      type: String,
      default: "primary",
    },
    size: {
      type: String,
      default: "small",
    },
  },

  data() {
    return {
      dialogOpen: false,
      uploading: false,
      validationUrl: null,
      uploadError: null,
      hasValidatorApiKey: false,
      checkingHasValidatorApiKey: false,
      validatorApiKeyFormValid: false,
      validatorApiKey: "",
      maxWidth: "800px",
      validatorApiKeyRules: [
        (v) => v.length > 0 || this.$t("validator_api_key_invalid"),
        (v) =>
          v.match(/^[a-zA-Z0-9]{8}\.[a-zA-Z0-9]{48}$/) ||
          this.$t("validator_api_key_invalid"),
      ],
      apiKeyUrl: "/api/validator/api-key/",
    };
  },

  computed: {
    ...mapGetters({
      counterValidatorUrl: "counterValidatorUrl",
    }),
    uploadUrl() {
      if (this.fetchAttemptId) {
        return `/api/validator/upload-sushi-fetchattempt/${this.fetchAttemptId}/`;
      }
      if (this.mduId) {
        return `/api/validator/upload-mdu/${this.mduId}/`;
      }
      return null;
    },
  },

  methods: {
    ...mapActions({
      showSnackbar: "showSnackbar",
    }),
    async open() {
      this.dialogOpen = true;
      await this.checkHasValidatorApiKey();
      if (this.hasValidatorApiKey) {
        await this.uploadToValidator();
      }
    },
    async uploadToValidator() {
      if (!this.uploadUrl) {
        console.error(
          "No upload URL - either fetchAttemptId or mduId is required",
        );
        return;
      }
      this.validationUrl = null;
      this.uploadError = null;
      this.uploading = true;
      const { response, error } = await this.http({
        url: this.uploadUrl,
        method: "post",
        dontShowError: true,
      });
      if (error) {
        this.uploadError = this.errorMessageFromAxios(error);
      } else {
        this.validationUrl = response.data.validation_url;
      }
      this.uploading = false;
    },
    close() {
      this.dialogOpen = false;
      this.validationUrl = null;
      this.uploadError = null;
    },
    errorMessageFromAxios(error) {
      const data = error.response?.data;
      if (typeof data === "string") {
        return data;
      }
      if (
        Array.isArray(data) &&
        data.length > 0 &&
        typeof data[0] === "string"
      ) {
        return data.join("\n");
      }
      return JSON.stringify(data);
    },
    async checkHasValidatorApiKey() {
      this.checkingHasValidatorApiKey = true;
      const { response, error } = await this.http({
        url: this.apiKeyUrl,
        dontShowError: true,
      });
      if (error) {
        this.hasValidatorApiKey = false;
      } else {
        this.hasValidatorApiKey = response.data?.api_key_present ?? false;
      }
      this.checkingHasValidatorApiKey = false;
    },
    async saveValidatorApiKey() {
      const { response, error } = await this.http({
        url: this.apiKeyUrl,
        method: "post",
        data: {
          api_key: this.validatorApiKey,
        },
      });
      if (!error) {
        this.hasValidatorApiKey = true;
        this.showSnackbar({
          content: this.$t("validator_api_key_saved_success"),
          color: "success",
        });
        await this.uploadToValidator();
      }
    },
    async updateValidatorApiKey() {
      const { response, error } = await this.http({
        url: this.apiKeyUrl,
        method: "patch",
        data: {
          api_key: this.validatorApiKey,
        },
      });
      if (!error) {
        this.hasValidatorApiKey = true;
        this.showSnackbar({
          content: this.$t("validator_api_key_saved_success"),
          color: "success",
        });
        await this.uploadToValidator();
      }
    },
  },
};
</script>
