/**
 * What a page that lists the capture's players draws in a league the site does not publish
 * where no capture's table stands above it: that they could not be read, with a control that
 * reads the directory and the table it names again. The league gate holds the same two reads,
 * so the page is drawn as soon as they answer.
 */

import { EmptyState } from "../../../design/components/EmptyState";
import { useLanguage } from "../../../i18n/context";
import { newestDeviceTable } from "./reads";
import { useCaptureTable, useDirectory } from "./useForwardedReads";

export function TableUnread({ title }: { title: string }) {
  const { messages } = useLanguage();
  const directory = useDirectory();
  const reference = directory.data ? newestDeviceTable(directory.data) : null;
  const table = useCaptureTable(reference);
  const readAgain = () => {
    void directory.refetch();
    if (reference !== null) void table.refetch();
  };
  return (
    <EmptyState page title={title}>
      <button type="button" onClick={readAgain}>
        {messages.leagueMembers.retryPublishedRead}
      </button>
    </EmptyState>
  );
}
