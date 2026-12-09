import { useState } from 'react';

export function shanghaiToday() {
  return textObservationDate(new Date().toISOString());
}

export function textObservationDate(value: string) {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(new Date(value));
}

export function useTextObservationDate(asOf?: string) {
  const [date, setDate] = useState(shanghaiToday);
  return { date: asOf ?? date, setDate };
}

export function TextObservationDate({ value, onChange }: {
  value: string; onChange: (value: string) => void;
}) {
  return <label className="text-observation-date">
    文本观察日期
    <input type="date" value={value} max={shanghaiToday()}
      onChange={event => onChange(event.target.value)} />
  </label>;
}
