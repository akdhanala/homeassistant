import { Prose } from './Prose.tsx'
import './Hero.css'

const OTHER_PLACES = [[215, 190], [262, 352], [345, 130], [420, 345], [178, 285], [372, 402]]

function Receipt({ x, y }: { x: number; y: number }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <path className="shadow" d="M8 8h64v88l-8-7-8 7-8-7-8 7-8-7-8 7-8-7-8 7z" />
      <path className="paper" d="M0 0h64v88l-8-7-8 7-8-7-8 7-8-7-8 7-8-7-8 7z" />
      <path className="print" d="M12 18h28M12 32h40M12 44h34M12 62h16M40 62h12" />
    </g>
  )
}

function Outcome({ x, y, width, name }: { x: number; y: number; width: number; name: string }) {
  return (
    <g className={name}>
      <rect x={x} y={y} width={width} height="34" rx="17" />
      <text x={x + width / 2} y={y + 24} textAnchor="middle">{name}</text>
    </g>
  )
}

export function Hero({ text }: { text: string }) {
  return (
    <header className="band hero">
      <div className="hero-columns">
        <div>
          <h1>homeassistant</h1>
          <Prose text={text} />
          <a href="https://github.com/akdhanala/homeassistant">Code on GitHub</a>
        </div>
        <svg
          viewBox="60 40 580 460"
          role="img"
          aria-label="A phone's location with a 500 meter circle around it. A charge that matches a place inside the circle is ok. One that matches no place inside it is suspected."
        >
          <circle className="reach" cx="300" cy="270" r="210" />
          {OTHER_PLACES.map(([x, y]) => (
            <circle key={x} className="place" cx={x} cy={y} r="7" />
          ))}
          <path className="radius" d="M300 270 L118 375" />
          <text x="150" y="395">500 m</text>
          <circle className="halo" cx="300" cy="270" r="34" />
          <circle className="phone" cx="300" cy="270" r="17" />
          <text x="300" y="330" textAnchor="middle">phone</text>
          <Receipt x={385} y={175} />
          <Outcome x={387} y={278} width={60} name="ok" />
          <Receipt x={545} y={70} />
          <Outcome x={507} y={173} width={130} name="suspected" />
        </svg>
      </div>
    </header>
  )
}
