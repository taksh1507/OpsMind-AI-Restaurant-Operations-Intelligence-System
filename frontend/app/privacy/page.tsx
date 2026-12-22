import type { Metadata } from 'next'
import Link from 'next/link'

export const metadata: Metadata = { title: 'Privacy policy — OpsMind AI' }

// Fill these in, have the text reviewed, then remove the draft notice.
const BUSINESS = '[Your business name]'
const CONTACT = '[privacy contact email]'
const EFFECTIVE = '[effective date]'

const SECTIONS: [string, string[]][] = [
  ['Information we collect', [
    'Account: your name, email address, password (stored only as a hash), and optionally your phone number and dietary preferences.',
    'Bookings and orders: restaurant, date and time, party size, items, special instructions, notes and any reviews you write.',
    'Payments: amount, status and receipt number. Card, bank and UPI details are entered with the payment provider (Razorpay) and are not stored by us.',
    'Device and security: a push notification token if you allow notifications, a sign-in token kept on your device, and request information such as your IP address used to limit abuse.',
    'The app does not collect your location or contacts.',
  ]],
  ['How we use it', [
    'To create and secure your account, take bookings and orders, process payments and refunds, verify pickup and send service messages.',
    'Restaurants use their order and review data for their own operations and reporting.',
  ]],
  ['Who receives it', [
    'The restaurant you book or order from sees your name, email address, and your booking, order and review details.',
    'Service providers that run the service for us: hosting, email delivery, payment processing (Razorpay) and push delivery (Expo, Google and Apple).',
    'Restaurants may use AI services to analyse review text.',
    'We do not sell your personal information.',
  ]],
  ['How long we keep it', [
    'Account details are kept until you delete your account.',
    'Order, booking and payment records are kept after deletion, without your name or email, for accounting, tax and dispute handling. Copies in backups expire on the backup schedule.',
  ]],
  ['Your choices', [
    'You can view and edit your profile in the app, turn off notifications in your device settings, and delete your account.',
  ]],
]

export default function PrivacyPage() {
  return (
    <main className="mx-auto max-w-2xl space-y-4 p-4 sm:p-6">
      <h1 className="text-3xl font-extrabold">Privacy policy</h1>
      <p role="note" className="card p-4 text-sm font-semibold">Draft. Not yet reviewed or in effect.</p>
      <p className="text-muted">{BUSINESS} operates this restaurant booking and ordering service. Effective {EFFECTIVE}.</p>
      {SECTIONS.map(([title, items]) => (
        <section key={title} className="card space-y-2 p-5">
          <h2 className="text-lg font-extrabold">{title}</h2>
          <ul className="list-disc space-y-1 pl-5">{items.map((item) => <li key={item}>{item}</li>)}</ul>
        </section>
      ))}
      <section className="card space-y-2 p-5">
        <h2 className="text-lg font-extrabold">Delete your account or contact us</h2>
        <p><Link href="/delete-account" className="font-bold underline">Delete your account</Link> at any time. Questions and requests: {CONTACT}.</p>
      </section>
    </main>
  )
}
