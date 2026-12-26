import { useI18n } from "@wenyi/ui/i18n";
import { translateDesktop, type DesktopMessageKey } from "./desktopTranslations";

export { desktopDictionaries, translateDesktop } from "./desktopTranslations";

export function useDesktopI18n() {
  const { locale } = useI18n();
  return {
    locale,
    t: (key: DesktopMessageKey, values: Record<string, unknown> = {}) =>
      translateDesktop(locale, key, values),
  };
}