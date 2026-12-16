from fastapi_canon import Feature

from server.features.simulation.infrastructure.di import SimulationProvider

feature = Feature(name="simulation", providers=(SimulationProvider,))
