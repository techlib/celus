<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<template>
  <v-tooltip location="bottom" max-width="600px">
    <template #activator="{ props }">
      <v-chip
        v-bind="props"
        size="small"
        variant="outlined"
        color="counterRegistry"
        rounded="pill"
        class="registry_chip"
      >
        <template #prepend>
          <v-icon class="mr-1">fa fa-info-circle</v-icon>
        </template>
        <span>Registry</span>
      </v-chip>
    </template>
    <div>
      <div class="bold" v-text="$t('registry_info')"></div>
      <span>{{ props.text }}</span>
    </div>
  </v-tooltip>
</template>

<script setup lang="ts">
defineOptions({ name: "RegistryIcon" });

const props = defineProps<{
  text: string;
}>();
</script>

<style scoped>
.registry_chip {
  align-items: center;

  .v-icon {
    display: flex;
    align-items: center;
    line-height: 1;
  }
}
</style>
