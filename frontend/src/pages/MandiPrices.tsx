import { PageHeader } from "../components/ui";
import { MarketDashboard } from "../components/mandi/MarketDashboard";
import { useI18n } from "../lib/i18n";

export default function MandiPrices() {
  const { t } = useI18n();
  return (
    <>
      <PageHeader
        title={t("mandi.title")}
        subtitle={t("mandi.subtitle")}
      />
      <MarketDashboard />
    </>
  );
}
