import { ref, watch } from "vue";

const THEME_KEY = "rsscan-theme";
const currentTheme = ref(localStorage.getItem(THEME_KEY) || "light");

watch(
  currentTheme,
  (theme) => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem(THEME_KEY, theme);
  },
  { immediate: true }
);

export function useTheme() {
  const toggleTheme = () => {
    currentTheme.value = currentTheme.value === "light" ? "dark" : "light";
  };

  return {
    currentTheme,
    toggleTheme
  };
}
