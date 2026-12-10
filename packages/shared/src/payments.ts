/** Message shown when the payer returns from the gateway (?payment=<id>). */
export function paymentResult(status: string | undefined): {
  tone: "success" | "danger" | "info";
  text: string;
} {
  switch (status) {
    case "succeeded":
      return { tone: "success", text: "پرداخت با موفقیت تأیید شد." };
    case "failed":
      return { tone: "danger", text: "پرداخت ناموفق بود. مبلغی از حساب شما کسر نشده است." };
    case "cancelled":
      return { tone: "danger", text: "پرداخت لغو شد." };
    default:
      return {
        tone: "info",
        text: "نتیجه پرداخت هنوز از درگاه دریافت نشده است. چند لحظه بعد وضعیت را بررسی کنید.",
      };
  }
}
