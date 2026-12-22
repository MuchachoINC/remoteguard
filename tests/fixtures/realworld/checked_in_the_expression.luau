-- expect: RG005@6:medium
-- Each value is only read in the part of the expression its own type check leads to.
local Teams = require(script.Parent.Teams)
local remote = game.ReplicatedStorage.Remotes.JoinTeam

remote.OnServerEvent:Connect(function(player: Player, team: any, ready: any, options: any)
	local settings = type(options) == "table" and options or {}
	local name = if typeof(team) == "string" and #team <= 20 then string.lower(team) else "neutral"
	local isReady = if type(ready) == "boolean"
		then ready
		else not Teams.isReady(player)
	Teams.join(player, name, isReady, settings.color)
end)
