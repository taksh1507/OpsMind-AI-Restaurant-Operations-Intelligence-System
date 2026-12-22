'use client'

import { useState } from 'react'
import useSWR from 'swr'
import { api, when } from '@/lib/restaurant-api'
import { Header, Tabs } from '@/components/restaurant/ui'
import { ProfileForm } from '@/components/restaurant/ProfileForm'
import { Hours, Tables } from '@/components/restaurant/HoursAndTables'
import { AppMenu } from '@/components/restaurant/AppMenu'

type Tab = 'profile' | 'hours' | 'tables' | 'menu' | 'activity'

function Activity() {
  const { data } = useSWR('desk-activity', api.activity)
  return (
    <section className="card p-5">
      <ul className="divide-y divide-line text-sm">
        {data?.map((a) => (
          <li key={a.id} className="flex flex-wrap justify-between gap-2 py-2">
            <span><b>{a.action.replaceAll('_', ' ')}</b> · {a.entity} {a.entity_id}</span>
            <span className="text-muted">{a.actor ?? 'unknown'} · {when(a.at.endsWith('Z') || a.at.includes('+') ? a.at : `${a.at}Z`)}</span>
          </li>
        ))}
        {data?.length === 0 && <li className="text-muted">No activity yet.</li>}
      </ul>
    </section>
  )
}

export default function RestaurantSetupPage() {
  const [tab, setTab] = useState<Tab>('profile')
  return (
    <div className="space-y-5">
      <Header title="Restaurant setup">What customers see and how bookings behave.</Header>
      <Tabs value={tab} onChange={setTab} options={[['profile', 'Listing & rules'], ['hours', 'Hours'], ['tables', 'Tables'], ['menu', 'App menu'], ['activity', 'Staff activity']]} />
      {tab === 'profile' && <ProfileForm />}
      {tab === 'hours' && <Hours />}
      {tab === 'tables' && <Tables />}
      {tab === 'menu' && <AppMenu />}
      {tab === 'activity' && <Activity />}
    </div>
  )
}
