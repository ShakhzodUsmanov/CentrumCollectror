import { useEffect, useRef, useState } from 'react';
import { getAirports } from '../api.js';

let airportsCache = null;

export default function AirportInput({ id, label, value, onChange, placeholder, filterCodes }) {
  const [airports, setAirports] = useState(airportsCache || []);
  const [open, setOpen] = useState(false);
  const wrapRef = useRef(null);

  useEffect(() => {
    if (airportsCache) return;
    getAirports()
      .then((list) => {
        airportsCache = list;
        setAirports(list);
      })
      .catch(() => {});
  }, []);

  // When filterCodes is given, only suggest airports that have collected data.
  const pool = filterCodes ? airports.filter((a) => filterCodes.includes(a.code)) : airports;

  useEffect(() => {
    function handleOutside(e) {
      if (wrapRef.current && !wrapRef.current.contains(e.target)) {
        setOpen(false);
      }
    }
    document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, []);

  const query = value.trim().toLowerCase();
  const matches = query
    ? pool
        .filter(
          (a) => a.code.toLowerCase().startsWith(query) || a.city.toLowerCase().includes(query)
        )
        .slice(0, 8)
    : [];

  function selectAirport(code) {
    onChange(code);
    setOpen(false);
  }

  return (
    <div className="field airport-input" ref={wrapRef}>
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        value={value}
        onChange={(e) => {
          onChange(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}
        placeholder={placeholder}
        autoComplete="off"
      />
      {open && matches.length > 0 && (
        <ul className="airport-suggestions">
          {matches.map((a) => (
            <li key={a.code} onMouseDown={() => selectAirport(a.code)}>
              <span className="suggestion-code">{a.code}</span>
              <span className="suggestion-city">{a.city}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
